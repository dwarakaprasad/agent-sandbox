import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sbxctl import capabilities, cli, config, kits, log, sbx


class ConfigTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": folder.name})
        env.start()
        self.addCleanup(env.stop)
        self.profiles = Path(folder.name) / "sbxctl" / "profiles"
        self.profiles.mkdir(parents=True)

    def load(self, text, name="test"):
        (self.profiles / f"{name}.toml").write_text(text)
        return config.load(name)

    def test_shipped_profiles_are_valid(self):
        profile = config.load("example")
        self.assertEqual(profile["sandbox"]["name"], "my-project")
        self.assertEqual(profile["sandbox"]["kit"], "claude")

    def test_override_merges_tables_and_replaces_lists(self):
        profile = self.load("extends = \"base\"\n[tools]\njava = \"17\"\n[shell]\nplugins = [\"docker\"]")
        self.assertEqual(profile["tools"]["java"], "17")
        self.assertEqual(profile["tools"]["node"], "24")
        self.assertEqual(profile["shell"]["plugins"], ["docker"])

    def test_invalid_settings_are_rejected(self):
        for text in [
            "[workspace]\npath = \"/home/me\"",
            "[workspace]\nmount = \"/home/me\"",
            "[workspace]\nworkdir = \"../other\"",
            "[workspace]\nworkdir = \"/etc\"",
            "[workspace]\nrepositories = [\"no-owner\"]",
            "[identities]\nanthropic = \"key\"",
            "[identities]\naws = \"key\"",
            "[tools]\nnonsense = \"1\"",
            "[tools]\njava = 21",
            "[tools]\njava = \">21\"",
            "[tools]\njava = \">=\"",
            "[sandbox]\nname = \"-bad\"",
            "[sandbox]\nkit = \"--template\"",
            "[sandbox]\ncpus = true",
            "[remote_control]\nspawn = \"many\"",
            "[remote_control]\nspawn = [\"same-dir\"]",
            "[unknown]\na = 1",
            "sandbox = \"text\"",
            "not toml",
        ]:
            with self.subTest(text), self.assertRaises(config.ConfigError):
                self.load(text)

    def test_loops_and_path_names_are_rejected(self):
        (self.profiles / "a.toml").write_text("extends = \"b\"")
        (self.profiles / "b.toml").write_text("extends = \"a\"")
        for name in ["a", "../secrets", "absent"]:
            with self.subTest(name), self.assertRaises(config.ConfigError):
                config.load(name)


class CapabilitiesTest(unittest.TestCase):
    def test_version_matching(self):
        for version, required, expected in [
            ("21.0.5", "21", True), ("21", "21", True), ("210.1", "21", False),
            ("2.1", "21", False), ("24.1.0", "24.1", True), ("24", "24.1", False),
            ("installed", "present", True), ("installed", ">=2.1", False),
            ("2.1.306", ">=2.1.358", False), ("2.1.358", ">=2.1.358", True),
            ("2.1.1000", ">=2.1.358", True), ("2.2", ">=2.1.358", True), ("2.1", ">=2.1.0", True),
        ]:
            with self.subTest(version=version, required=required):
                self.assertEqual(capabilities.satisfies(version, required), expected)

    def test_probe_script_runs(self):
        with mock.patch.dict(capabilities.PROBES, {"g++": "false"}):
            script = capabilities.probe_script(["bash", "g++"])
        output = subprocess.run(["bash", "-s"], input=script, capture_output=True, text=True, check=True).stdout
        found = capabilities.parse_probe(output, ["bash", "g++"])
        self.assertRegex(found["bash"], r"^\d+\.\d+")
        self.assertIsNone(found["g++"])

    def test_unreported_tool_is_an_error_not_missing(self):
        with self.assertRaises(ValueError):
            capabilities.parse_probe("git\tyes\tgit version 2.47.3\n", ["git", "java"])


class KitsTest(unittest.TestCase):
    def test_removes_only_its_own_sandbox_even_after_failure(self):
        created = []
        with mock.patch.object(sbx, "create", side_effect=lambda name, *a, **k: created.append(name)), \
                mock.patch.object(sbx, "run_script", side_effect=sbx.SbxError("boom")), \
                mock.patch.object(sbx, "names", side_effect=lambda: ["users-own", *created]), \
                mock.patch.object(sbx, "remove") as remove, \
                contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(sbx.SbxError):
                kits.measure(kits.Candidate("claude"), {"git": "present"})
        remove.assert_called_once_with(created[0])

    def test_ranking(self):
        def results(*statuses):
            return [capabilities.Result("t", "1", status, "1") for status in statuses]
        ranked = kits.rank({
            "few": results("ok", "missing"),
            "conflict": results("ok", "mismatch"),
            "best": results("ok", "ok"),
        })
        self.assertEqual([kit for kit, _ in ranked], ["best", "few", "conflict"])

    def test_failed_kit_is_reported_with_a_failing_exit_code(self):
        good = [capabilities.Result(t, w, "ok", "1") for t, w in config.load("base")["tools"].items()]
        out, err = io.StringIO(), io.StringIO()

        def measure(candidate, _required):
            if candidate.kit == "shell":
                raise sbx.SbxError("boom")
            return good

        with mock.patch.object(kits, "measure", side_effect=measure), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["kits", "evaluate"]), 1)
        self.assertIn("Best match among the measured kits: claude", out.getvalue())
        self.assertIn("shell: could not be measured", err.getvalue())


class SbxTest(unittest.TestCase):
    def test_create_never_passes_a_host_path(self):
        with mock.patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "", "")
            sbx.create("box", "claude", 2, "2g")
        self.assertEqual(run.call_args.args[0], [
            "sbx", "--no-input", "create", "--name", "box", "--cpus", "2", "--memory", "2g", "claude"])

    def test_errors_are_redacted(self):
        with mock.patch.object(subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 1, "", "bad token ghs_abc123")
            with self.assertRaises(sbx.SbxError) as caught:
                sbx.names()
        self.assertNotIn("ghs_abc123", str(caught.exception))


class RedactionTest(unittest.TestCase):
    def test_known_credentials_are_removed(self):
        for secret in [
            "ghs_12345_eyJhbGci.eyJpc3Mi.c2ln-x_y", "gho_abcdef", "github_pat_11AA_bb",
            "eyJhbGciOi.eyJpc3MiOi.c2lnbmF0", "sk-proj-abcdefgh1234",
            "-----BEGIN RSA PRIVATE KEY-----\nMIIE\n-----END RSA PRIVATE KEY-----",
        ]:
            with self.subTest(secret):
                self.assertEqual(log.redact(f"a {secret} b"), "a [REDACTED] b")


if __name__ == "__main__":
    unittest.main()
