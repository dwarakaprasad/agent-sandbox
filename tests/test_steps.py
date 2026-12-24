import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sbxctl import config, github_app, identities, lifecycle, sbx, token_helper
from sbxctl.steps import credentials, network, workspace
from sbxctl.validate import FAIL, PASS, SKIPPED, github

BOX = {"sandbox": {"name": "box"}}


class StepTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        quiet = contextlib.redirect_stderr(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.home), "GIT_CONFIG_NOSYSTEM": "1"}

    def bash(self, _name, script, timeout=0):
        script = script.replace(lifecycle.WORKSPACE, str(self.home))
        done = subprocess.run(["bash", "-s"], input=script, capture_output=True, text=True, env=self.env)
        if done.returncode:
            raise sbx.SbxError(done.stderr)
        return done.stdout


class NetworkTest(StepTest):
    def test_rules_are_reconciled(self):
        rules = [{"id": "1", "decision": "allow", "resources": ["keep.com"]},
                 {"id": "2", "decision": "allow", "resources": ["old.com"]},
                 {"id": "3", "decision": "allow", "resources": ["bad.com"]}]
        profile = {**BOX, "network": {"allow": ["keep.com", "new.com"], "deny": ["bad.com"]}}
        with mock.patch.object(sbx, "network_rules", return_value=rules), \
                mock.patch.object(sbx, "remove_network_rule") as removed, \
                mock.patch.object(sbx, "add_network_rule") as added:
            network.apply(profile)
        self.assertEqual([c.args[1] for c in removed.call_args_list], ["2", "3"])
        self.assertEqual([c.args[1:] for c in added.call_args_list], [("deny", "bad.com"), ("allow", "new.com")])

    def test_only_rules_added_to_this_sandbox_are_managed(self):
        def rule(**changes):
            return {"id": "x", "scope": "sandbox:box", "editable": True, "decision": "allow",
                    "resources": ["a"], "provenance": {"created_via": "added"}, **changes}
        listed = [rule(id="mine"), rule(scope="global"), rule(scope="sandbox:box2"), rule(editable=False),
                  rule(provenance={"created_via": "approval"})]
        with mock.patch.object(sbx, "_run", return_value=json.dumps({"rules": listed})):
            self.assertEqual([r["id"] for r in sbx.network_rules("box")], ["mine"])


class CredentialsTest(StepTest):
    ENTRY = {"client_id": "x", "installation_id": "1", "private_key": "/k", "bot": "my-bot[bot]"}

    def test_github_is_set_up_and_can_be_rerun(self):
        profile = {**BOX, "identities": {"github": "a"}}
        with mock.patch.object(identities, "get", return_value=self.ENTRY), \
                mock.patch.object(github_app, "installation_token", return_value="ghs_x"), \
                mock.patch.object(github_app, "call", return_value={"id": 7}), \
                mock.patch.object(sbx, "run_script", side_effect=self.bash), \
                mock.patch.object(sbx, "set_secret") as stored:
            credentials.apply_github(profile)
            credentials.apply_github(profile)
        self.assertEqual(stored.call_args.args[:2], ("box", "github"))
        self.assertNotIn("ghs_", str(stored.call_args))
        settings = (self.home / ".gitconfig").read_text()
        self.assertIn("7+my-bot[bot]@users.noreply.github.com", settings)
        self.assertEqual(settings.count("insteadOf"), 2)
        with mock.patch.object(sbx, "run_script", side_effect=self.bash), \
                mock.patch.object(sbx, "secrets", return_value={"github"}), \
                mock.patch.object(sbx, "remove_secret") as removed:
            credentials.apply_github(BOX)
        removed.assert_called_once_with("box", "github")
        self.assertNotIn("my-bot", (self.home / ".gitconfig").read_text())

    def test_dropped_services_are_removed(self):
        with mock.patch.object(sbx, "secrets", return_value={"openai", "anthropic"}), \
                mock.patch.object(sbx, "remove_secret") as removed:
            credentials.apply_services(BOX)
        removed.assert_called_once_with("box", "openai")

    def test_service_key_is_printed_only_by_the_helper(self):
        key = self.home / "key"
        key.write_text("sk-abc\n")
        key.chmod(0o600)
        with mock.patch.object(identities, "get", return_value={"key_file": str(key)}):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(token_helper.main(["--identities", "f", "openai", "work"]), 0)
            self.assertEqual(out.getvalue(), "sk-abc\n")
        key.write_text("two words\n")
        with self.assertRaises(config.ConfigError):
            identities.read_key(key)


class WorkspaceTest(StepTest):
    def test_existing_folders_are_never_touched(self):
        for folder, origin in [("same", "https://github.com/Me/Same.git"), ("ssh", "git@github.com:me/ssh"),
                               ("other", "https://github.com/me/not-other"),
                               ("suffix", "https://github.com/xme/suffix")]:
            subprocess.run(["git", "init", "-q", self.home / folder], check=True, env=self.env)
            subprocess.run(["git", "-C", self.home / folder, "remote", "add", "origin", origin], check=True, env=self.env)
        (self.home / "files").mkdir()
        (self.home / "files" / "note").write_text("x")
        with mock.patch.object(sbx, "run_script", side_effect=self.bash):
            workspace.apply({**BOX, "workspace": {"repositories": ["me/same", "me/ssh"]}})
            for name in ("other", "suffix", "files"):
                with self.subTest(name), self.assertRaises(lifecycle.LifecycleError):
                    workspace.apply({**BOX, "workspace": {"repositories": [f"me/{name}"]}})
        self.assertTrue((self.home / "files" / "note").exists())


class GitHubChecksTest(StepTest):
    def results(self, state="running", script=None, secrets=()):
        profile = {**BOX, "network": {"deny": ["bad.com", "worse.com:443", "*.any.com"]},
                   "workspace": {"repositories": ["me/a"]}}
        with mock.patch.object(sbx, "inspect", return_value={"state": state}), \
                mock.patch.object(sbx, "run_script", side_effect=script), \
                mock.patch.object(sbx, "secrets", return_value=set(secrets)):
            return {check.name: check.status for check in github.checks(profile)}

    def test_nothing_passes_when_the_sandbox_fails(self):
        found = self.results(script=sbx.SbxError("boom"), secrets=["github"])
        self.assertNotIn(PASS, found.values())
        self.assertEqual(found["no personal GitHub secret for all sandboxes"], FAIL)
        self.assertEqual(self.results(script=lambda *a, **k: "")["no key or real token inside"], FAIL)

    def test_denied_hosts_are_tried_with_or_without_a_port(self):
        found = self.results(script=lambda *a, **k: "Blocked by policy")
        self.assertEqual((found["bad.com is blocked"], found["worse.com:443 is blocked"]), (PASS, PASS))
        self.assertNotIn("*.any.com is blocked", found)

    def test_stopped_sandbox_is_skipped(self):
        self.assertEqual(self.results(state="stopped")["can read me/a"], SKIPPED)

    def test_leaks_are_found(self):
        leak = self.home / "leak"
        leak.write_text("token ghs_" + "a" * 30)
        script = github._LEAKS.replace("/home/agent /etc /run /tmp /var/tmp", str(self.home))
        self.assertIn(str(leak), self.bash("", script))
        header = "-----BEGIN RSA " + "PRIVATE KEY-----"
        for text, expected in [(header + "\n...\n", False), (header + "\n" + "Ab1/" * 16, True),
                               ('"' + header + "\\n" + "Ab1/" * 16, True)]:
            leak.write_text(text)
            with self.subTest(text):
                self.assertEqual(str(leak) in self.bash("", script), expected)


class ProfileTest(StepTest):
    def test_conflicting_or_unsafe_settings_are_rejected(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.home)}):
            folder = self.home / "sbxctl" / "profiles"
            folder.mkdir(parents=True)
            for text in ['[network]\nallow = ["a.com"]\ndeny = ["a.com"]', '[network]\nallow = ["--all"]',
                         '[network]\nallow = ["a.com,b.com"]', '[identities]\ngroq = "a"',
                         '[workspace]\nrepositories = ["me/.."]', '[workspace]\nrepositories = ["me/a", "you/A"]']:
                (folder / "p.toml").write_text(text)
                with self.subTest(text), self.assertRaises(config.ConfigError):
                    config.load("p")


if __name__ == "__main__":
    unittest.main()
