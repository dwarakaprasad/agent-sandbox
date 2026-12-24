import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sbxctl import cli, config, lifecycle, sbx
from sbxctl.steps import skills
from sbxctl.validate import FAIL, PASS, PENDING
from sbxctl.validate import skills as checks

PROFILE = {"sandbox": {"name": "box"}, "skills": [{"repo": "a/b", "select": ["pdf", "docx"]}]}


class SkillsTest(unittest.TestCase):
    def test_only_missing_skills_are_added(self):
        store = ["pdf", "mine"]
        with mock.patch.object(sbx, "skills", side_effect=lambda: list(store)), \
                mock.patch.object(sbx, "add_skills", side_effect=lambda _, names: store.extend(names)) as add, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(skills.gaps(PROFILE), ["add shared skill docx from a/b"])
            skills.apply(PROFILE)
            skills.apply(PROFILE)
        add.assert_called_once_with("a/b", ["docx"])

    def test_nothing_is_ever_forced_when_adding(self):
        with mock.patch.object(sbx, "_run") as run:
            sbx.add_skills("a/b", ["pdf"])
        self.assertEqual(run.call_args.args[0], ["skills", "add", "a/b", "--skill", "pdf"])

    def run_cli(self, *args, answer="yes"):
        out = io.StringIO()
        with mock.patch.object(sbx, "skills", return_value=["pdf"]), mock.patch.object(sbx, "_run") as run, \
                mock.patch("builtins.input", return_value=answer), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            return cli.main(["skills", *args]), run.called

    def test_shared_skills_change_only_after_confirmation(self):
        self.assertEqual(self.run_cli("remove", "pdf", answer="no"), (1, False))
        self.assertEqual(self.run_cli("update", "pdf", answer=""), (1, False))
        self.assertEqual(self.run_cli("remove", "other"), (1, False))
        self.assertEqual(self.run_cli("add", "a/b", "pdf"), (1, False))
        self.assertEqual(self.run_cli("remove", "pdf"), (0, True))

    def test_profile_must_name_its_skills(self):
        for skill in ({"repo": "a/b"}, {"repo": "a/b", "select": []}, {"repo": "a/b", "select": ["--force"]}):
            with self.subTest(skill), self.assertRaises(config.ConfigError):
                config._check({"skills": [skill]})

    def validate(self, output=None, script=None):
        with mock.patch.object(sbx, "inspect", return_value={"state": "running"}), \
                mock.patch.object(sbx, "run_script", return_value=output, side_effect=script):
            return [check.status for check in checks.checks(PROFILE)]

    def test_validation(self):
        self.assertEqual(self.validate("complete\n"), [PASS, PASS, PASS])
        self.assertEqual(self.validate("missing pdf\nwritable\nhidden pdf\ncomplete\n"), [FAIL, FAIL, PENDING])
        self.assertEqual(self.validate("no store\n"), [FAIL])
        self.assertEqual(self.validate(""), [FAIL])

    def test_check_script(self):
        with tempfile.TemporaryDirectory() as home:
            store, work = Path(home) / "store", Path(home) / "work"
            for folder in (store / "pdf", store / "tdd", work / "repo/.claude/skills/tdd"):
                folder.mkdir(parents=True)
                (folder / "SKILL.md").write_text("x")

            def script(_name, text, timeout=0):
                text = text.replace(lifecycle.SKILLS_MOUNT, str(store)).replace(lifecycle.WORKSPACE, str(work))
                return subprocess.run(["bash", "-s"], input=text, capture_output=True, text=True, check=True).stdout

            self.assertEqual(self.validate(script=script), [FAIL, FAIL, PENDING])
            self.assertFalse((store / ".sbxctl-check").exists())


if __name__ == "__main__":
    unittest.main()
