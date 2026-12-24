import contextlib
import io
import unittest
from unittest import mock

from sbxctl import claude, config, lifecycle, remote, sbx
from sbxctl.validate import FAIL, PASS, SKIPPED
from sbxctl.validate import remote as checks

PROFILE = {"sandbox": {"name": "box"}, "remote_control": {"spawn": "same-dir", "capacity": 5}}
HEAD = "0 |/w/repo|same-dir|5\n2.1.358\n2.1.358\n"
CONNECTED = HEAD + "·✔︎· Connected · repo\nCapacity: 1/5\nhttps://claude.ai/code?environment=env_1\n"
ASKING = HEAD + "Trust this folder?\n"
ENDED = "1 1|/w/repo|same-dir|5\n\n2.1.358\nError: something broke\n"


class RemoteTest(unittest.TestCase):
    def setUp(self):
        quiet = contextlib.redirect_stderr(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def read(self, text):
        with mock.patch.object(sbx, "run_script", return_value=text):
            return remote.read("box")

    def test_states(self):
        for text, state in [
            ("absent\n", "stopped"), (CONNECTED, "connected"), (ASKING, "asking"), (ENDED, "ended"),
            (HEAD, "starting"), (CONNECTED.replace("✔︎", "x"), "reconnecting"),
            (HEAD + "Enable Remote Control? (y/n)\n", "asking"),
            (HEAD + "Trust this folder? Yes\nEnable Remote Control? (y/n) y\n" + CONNECTED[len(HEAD):], "connected"),
        ]:
            with self.subTest(state):
                self.assertEqual(self.read(text).state, state)
        with self.assertRaises(lifecycle.LifecycleError):
            self.read("")

    def test_status_explains_an_end_and_a_newer_version(self):
        self.assertIn(["reason", "Error: something broke (exit 1)"], remote.describe(self.read(ENDED)))
        newer = self.read(CONNECTED.replace("2.1.358\n2.1.358", "2.1.358\n2.1.360"))
        self.assertIn("2.1.360 is installed", remote.describe(newer)[-1][1])

    def test_options(self):
        self.assertEqual(remote.options(PROFILE), ("same-dir", 5))
        self.assertEqual(remote.options(PROFILE, "worktree", 2), ("worktree", 2))
        self.assertEqual(remote.options(PROFILE, "session"), ("session", None))
        with self.assertRaises(config.ConfigError):
            remote.options(PROFILE, "session", 2)

    def start(self, *states, **options):
        scripts = []

        def run_script(_name, script, timeout=0):
            scripts.append(script)
            if script == remote._STATUS:
                return states[min(sum(s == remote._STATUS for s in scripts), len(states)) - 1]
            return "yes\n"

        with mock.patch.object(lifecycle, "require", return_value={"state": "running"}), \
                mock.patch.object(lifecycle, "existing_workdir", return_value="/w/repo"), \
                mock.patch.object(claude, "status", return_value=("claude.ai", True)), \
                mock.patch.object(remote, "time", mock.Mock(monotonic=mock.Mock(side_effect=range(0, 9999)))), \
                mock.patch.object(sbx, "run_script", side_effect=run_script):
            try:
                return remote.start(PROFILE, **options)
            finally:
                self.scripts = [script for script in scripts if script != remote._STATUS]

    def test_start(self):
        self.assertEqual(self.start("absent\n", HEAD, CONNECTED).state, "connected")
        self.assertIn("--spawn same-dir --capacity 5", self.scripts[0])
        self.start("absent\n", CONNECTED, mode="session")
        self.assertNotIn("--capacity", self.scripts[0])

    def test_start_refuses_a_second_server_and_reports_failure(self):
        with self.assertRaisesRegex(lifecycle.LifecycleError, "already runs"):
            self.start(CONNECTED)
        self.assertEqual(self.scripts, [])
        with self.assertRaisesRegex(lifecycle.LifecycleError, "something broke"):
            self.start("absent\n", ENDED)

    def test_questions_are_never_answered_for_the_user(self):
        with mock.patch("sys.stdin.isatty", return_value=False), \
                self.assertRaisesRegex(lifecycle.LifecycleError, "in a terminal"):
            self.start("absent\n", ASKING, ASKING, ENDED)
        self.assertTrue(any("C-c" in script for script in self.scripts))

    def test_validation(self):
        for text, expected in [(CONNECTED, PASS), (ENDED, FAIL), ("absent\n", SKIPPED), ("", FAIL)]:
            with self.subTest(expected), mock.patch.object(sbx, "inspect", return_value={"state": "running"}), \
                    mock.patch.object(sbx, "run_script", return_value=text):
                self.assertEqual(checks.checks(PROFILE)[0].status, expected)


if __name__ == "__main__":
    unittest.main()
