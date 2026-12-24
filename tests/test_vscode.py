import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from sbxctl import editor, lifecycle, sbx
from sbxctl.steps import vscode
from sbxctl.validate import FAIL, PASS, PENDING, SKIPPED, Check
from sbxctl.validate import vscode as checks

PROFILE = {"sandbox": {"name": "box"}, "shell": {}, "vscode": {"extensions": ["Anthropic.claude-code"]}}


class VSCodeTest(unittest.TestCase):
    def setUp(self):
        quiet = contextlib.redirect_stderr(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_settings_are_merged_and_rerun_writes_nothing(self):
        current = {"editor.fontSize": 9, "git.terminalAuthentication": True}
        with mock.patch.object(vscode, "read_settings", return_value=current), \
                mock.patch.object(vscode, "installed_extensions", return_value=None), \
                mock.patch.object(sbx, "run_script") as run:
            vscode.apply(PROFILE)
            self.assertIn('"editor.fontSize": 9', run.call_args.args[1])
            self.assertIn('"git.terminalAuthentication": false', run.call_args.args[1])
            run.reset_mock()
            current.update(vscode.wanted_settings(PROFILE))
            vscode.apply(PROFILE)
            run.assert_not_called()

    def test_settings_that_cannot_be_read_are_left_alone(self):
        with mock.patch.object(sbx, "run_script", return_value='{"a": 1, // note\n}') as run, \
                self.assertRaises(lifecycle.LifecycleError):
            vscode.apply(PROFILE)
        self.assertEqual(run.call_count, 1)

    def test_extensions(self):
        with mock.patch.object(vscode, "installed_extensions", side_effect=[set(), {"anthropic.claude-code"}]), \
                mock.patch.object(sbx, "host_allowed", return_value=True), \
                mock.patch.object(sbx, "run_script") as run:
            vscode.install_extensions(PROFILE)
        self.assertEqual(run.call_count, 1)
        with mock.patch.object(vscode, "installed_extensions", return_value=set()), \
                mock.patch.object(sbx, "host_allowed", side_effect=lambda _, host: "gallery" not in host), \
                mock.patch.object(sbx, "run_script") as run, \
                self.assertRaisesRegex(lifecycle.LifecycleError, "anthropic.gallerycdn"):
            vscode.install_extensions(PROFILE)
        run.assert_not_called()

    def test_validation(self):
        good = vscode.wanted_settings(PROFILE)
        for settings, installed, expected in [
            (good, {"anthropic.claude-code"}, [PASS, PASS, PASS]), (good, None, [PASS, PASS, PENDING]),
            ({}, set(), [PASS, FAIL, FAIL]),
        ]:
            with mock.patch.object(sbx, "inspect", return_value={"state": "running"}), \
                    mock.patch.object(sbx, "run_script", return_value=json.dumps(settings)), \
                    mock.patch.object(checks, "personal_token", return_value=Check("", "", PASS)), \
                    mock.patch.object(vscode, "installed_extensions", return_value=installed):
                self.assertEqual([check.status for check in checks.checks(PROFILE)], expected)

    def test_personal_token_search_never_passes_by_accident(self):
        for output, expected in [("SBXCTL 5 0", PASS), ("SBXCTL 5 1", FAIL), ("SBXCTL 0 0", SKIPPED), ("", FAIL)]:
            with self.subTest(output), mock.patch.object(sbx, "run_script", return_value=output):
                self.assertEqual(checks.personal_token("box").status, expected)
        with mock.patch.object(sbx, "run_script", side_effect=sbx.SbxError("boom")):
            self.assertEqual(checks.personal_token("box").status, FAIL)


class EditorTest(unittest.TestCase):
    def open(self, token=PASS, listed=""):
        with tempfile.TemporaryDirectory() as home, \
                mock.patch.dict(os.environ, {"XDG_DATA_HOME": home}), \
                mock.patch.object(shutil, "which", return_value="/bin/code"), \
                mock.patch.object(subprocess, "run") as run, \
                mock.patch.object(sbx, "ssh_ready", return_value=True), \
                mock.patch.object(lifecycle, "require", return_value={"state": "running"}), \
                mock.patch.object(lifecycle, "existing_workdir", return_value="/w"), \
                mock.patch.object(vscode, "apply_settings"), \
                mock.patch.object(vscode, "install_extensions"), \
                mock.patch.object(vscode, "installed_extensions", return_value=set()), \
                mock.patch.object(checks, "personal_token", return_value=Check("", "", token, "token found")), \
                contextlib.redirect_stderr(io.StringIO()) as log:
            run.return_value = subprocess.CompletedProcess([], 0, listed, "")
            editor.open_sandbox(PROFILE)
            commands = [call.args[0] for call in run.call_args_list]
            for command in commands:  # never the user's own VS Code
                self.assertEqual(command[1:4:2], ["--user-data-dir", "--extensions-dir"])
                self.assertTrue(command[2].startswith(home) and command[4].startswith(home))
        return commands, log.getvalue()

    def test_opens_a_separate_instance_with_a_warning(self):
        commands, log = self.open()
        self.assertEqual(commands[1][5:], ["--install-extension", editor.REMOTE_SSH])
        self.assertEqual(commands[-1][-2:], ["ssh-remote+box.sbx", "/w"])
        self.assertIn("do not sign in to GitHub", log)
        self.assertEqual(len(self.open(listed=editor.REMOTE_SSH + "\n")[0]), 2)

    def test_a_personal_token_is_an_error(self):
        with self.assertRaisesRegex(lifecycle.LifecycleError, "token found"):
            self.open(token=FAIL)


if __name__ == "__main__":
    unittest.main()
