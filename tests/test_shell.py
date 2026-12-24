import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sbxctl import sbx
from sbxctl.steps import shell
from sbxctl.validate import FAIL, PASS, PENDING, SKIPPED, access


class ShellStepTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.environment = self.home / "environment"
        for path in ("themes/robbyrussell.zsh-theme", "plugins/git/x", "oh-my-zsh.sh"):
            file = self.home / ".oh-my-zsh" / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        # Stand-ins, so that the test never touches this machine's accounts.
        fake = self.home / "bin"
        fake.mkdir()
        for name, body in {"zsh": "", "getent": f'echo "u:x:1:1::/:{fake}/zsh"', "sudo": "exit 9"}.items():
            (fake / name).write_text(f"#!/bin/bash\n{body}\n")
            (fake / name).chmod(0o755)
        self.env = {"PATH": f"{fake}:{os.environ['PATH']}", "HOME": str(self.home)}

    def run_script(self, _name, script, timeout=0):
        done = subprocess.run(["bash", "-s"], input=script.replace(shell.ENVIRONMENT, str(self.environment)),
                              capture_output=True, text=True, env=self.env)
        if done.returncode:
            raise sbx.SbxError(done.stderr)
        return done.stdout

    def profile(self, theme="robbyrussell", plugins=("git",), **more):
        return {"sandbox": {"name": "box"}, "shell": {"theme": theme, "plugins": list(plugins)}, **more}

    def call(self, function, profile):
        with mock.patch.object(sbx, "run_script", side_effect=self.run_script), \
                contextlib.redirect_stderr(io.StringIO()) as log:
            return function(profile), log.getvalue()

    def test_rerun_changes_nothing_and_user_lines_survive(self):
        zshrc = self.home / ".zshrc"
        zshrc.write_text("alias mine=1\n")
        self.assertIn(".zshrc", self.call(shell.gaps, self.profile())[0][0])
        self.assertEqual(zshrc.read_text(), "alias mine=1\n")
        self.call(shell.apply, self.profile())
        with zshrc.open("a") as file:
            file.write("alias later=2\n")
        self.call(shell.apply, self.profile(plugins=()))
        text = zshrc.read_text()
        self.assertEqual((text.count("alias mine=1"), text.count("alias later=2"), text.count("ZSH_THEME")), (1, 1, 1))
        self.assertIn("plugins=()", text)
        self.assertIn("already configured", self.call(shell.apply, self.profile(plugins=()))[1])
        self.assertEqual(self.call(shell.gaps, self.profile(plugins=()))[0], [])

    def test_environment_has_placeholders_and_no_repeated_path(self):
        self.call(shell.apply, self.profile(identities={"github": "a", "openai": "b"}))
        out = subprocess.run(["sh", "-c", f'. {self.environment}; . {self.environment}; echo "$OPENAI_API_KEY $PATH"'],
                             capture_output=True, text=True, env=self.env, check=True).stdout
        self.assertTrue(out.startswith("proxy-managed "))
        self.assertEqual(out.count("/go/bin"), 1)

    def test_unknown_theme_or_plugin_changes_nothing(self):
        for profile in (self.profile(theme="nope"), self.profile(plugins=["nope"])):
            with self.assertRaisesRegex(sbx.SbxError, "nope"):
                self.call(shell.apply, profile)
            self.assertFalse((self.home / ".zshrc").exists())


class AccessTest(unittest.TestCase):
    PROFILE = {"sandbox": {"name": "box"}, "tools": {"node": "24"}, "shell": {}}
    GOOD = "banner\nSBXCTL-BEGIN\nnode=/usr/local/bin/node\nJAVA_HOME=/j\nPROXY=p\nSBXCTL-END\n"

    def results(self, execute, ssh=None, ready=True, state="running"):
        with mock.patch.object(sbx, "inspect", return_value={"state": state}), \
                mock.patch.object(sbx, "has_directory", return_value=True), \
                mock.patch.object(sbx, "execute", side_effect=execute), \
                mock.patch.object(sbx, "ssh_ready", return_value=ready), \
                mock.patch.object(sbx, "ssh", side_effect=ssh):
            return {check.name: check.status for check in access.checks(self.PROFILE)}

    def ssh(self, _name, command, forward_agent=False, interactive=False):
        if interactive:
            return '$ echo "zsh=<$ZSH_VERSION>"\nzsh=<5.9>\n'
        return "agent=[]\n" if forward_agent else self.GOOD

    def test_all_routes_agree(self):
        self.assertEqual(set(self.results(lambda *_: self.GOOD, self.ssh).values()), {PASS})

    def test_a_route_with_other_or_missing_tools_fails(self):
        for bad in (self.GOOD.replace("/usr/local", "/usr"), self.GOOD.replace("/usr/local/bin/node", ""), ""):
            found = self.results(lambda _, command: bad if command[0] == "zsh" else self.GOOD, self.ssh)
            self.assertEqual((found["Bash"], found["Zsh"]), (PASS, FAIL))

    def test_tool_missing_everywhere_fails(self):
        bad = self.GOOD.replace("/usr/local/bin/node", "")
        self.assertEqual(self.results(lambda *_: bad, self.ssh)["Bash"], FAIL)

    def test_pending_and_skipped(self):
        self.assertEqual(self.results(lambda *_: self.GOOD, ready=False)["SSH"], PENDING)
        self.assertEqual(set(self.results(None, state="stopped").values()), {SKIPPED})


if __name__ == "__main__":
    unittest.main()
