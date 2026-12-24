import contextlib
import io
import subprocess
import unittest
from unittest import mock

from sbxctl import capabilities, config, lifecycle, sbx
from sbxctl.steps import tools
from sbxctl.validate import FAIL, PASS, SKIPPED
from sbxctl.validate import tools as tool_checks


class ToolsTest(unittest.TestCase):
    def apply(self, required, *states, approved=(), blocked=()):
        """states: what each probe finds, in order. Returns the installers that ran."""
        found = [capabilities.compare(state, required) for state in states]
        profile = {"sandbox": {"name": "box"}, "tools": required}
        with mock.patch.object(tools, "find", side_effect=found), \
                mock.patch.object(tools, "_install") as install, \
                mock.patch.object(sbx, "host_allowed", side_effect=lambda _, host: host not in blocked), \
                contextlib.redirect_stderr(io.StringIO()):
            self.install = install
            tools.apply(profile, approved)
        return [call.args[1:] for call in install.call_args_list]

    def test_nothing_runs_when_all_match(self):
        self.assertEqual(self.apply({"node": "24", "jq": "present"}, {"node": "24.1", "jq": "1"}), [])

    def test_only_gaps_are_installed(self):
        ran = self.apply({"zsh": "present", "jq": "present", "go": "1.27"},
                         {"zsh": None, "jq": "1", "go": None}, {"zsh": "5", "jq": "1", "go": "1.27.3"})
        self.assertEqual(ran, [("apt.sh", ["zsh"]), ("go.sh", ["1.27"])])

    def test_conflict_changes_nothing_until_approved(self):
        required, before = {"node": "24", "zsh": "present"}, {"node": "22.1", "zsh": None}
        with self.assertRaisesRegex(lifecycle.LifecycleError, "--approve-replace node"):
            self.apply(required, before)
        self.install.assert_not_called()
        ran = self.apply(required, before, {"node": "24.1", "zsh": "5"}, approved=["node"])
        self.assertIn(("node.sh", ["24"]), ran)

    def test_old_claude_is_updated_without_approval(self):
        ran = self.apply({"claude": ">=2.1.358"}, {"claude": "2.1.306"}, {"claude": "2.1.400"})
        self.assertEqual(ran, [("claude.sh", [">=2.1.358"])])
        with self.assertRaises(lifecycle.LifecycleError):
            self.apply({"claude": "2.1.300"}, {"claude": "2.1.306"})

    def test_impossible_requests_change_nothing(self):
        for tool, version in [("docker-engine", "present"), ("jq", "9"), ("claude", "present"), ("java", ">=21")]:
            with self.subTest(tool), self.assertRaisesRegex(lifecycle.LifecycleError, "cannot install"):
                self.apply({tool: version, "zsh": "present"}, {tool: None, "zsh": None})
            self.install.assert_not_called()

    def test_blocked_host_is_named_before_anything_changes(self):
        with self.assertRaisesRegex(lifecycle.LifecycleError, "go.dev"):
            self.apply({"go": "present", "zsh": "present"}, {"go": None, "zsh": None}, blocked=["go.dev"])
        self.install.assert_not_called()

    def test_failed_install_is_an_error(self):
        with self.assertRaisesRegex(lifecycle.LifecycleError, "still missing"):
            self.apply({"zsh": "present"}, {"zsh": None}, {"zsh": None})

    def test_every_shipped_tool_is_covered(self):
        known = set(tools._PACKAGES) | set(tools._SCRIPTS) | tools._WITH_NODE
        self.assertEqual({t for t in config.load("base")["tools"] if not t.startswith("docker")} - known, set())

    def test_installers_are_valid_bash(self):
        for script in tools.INSTALLERS.glob("*.sh"):
            with self.subTest(script.name):
                subprocess.run(["bash", "-n", script], check=True)

    def test_validation(self):
        profile = {"sandbox": {"name": "box"}, "tools": {"node": "24", "zsh": "present", "jq": "present"}}
        found = capabilities.compare({"node": "22", "zsh": None, "jq": "1"}, profile["tools"])
        with mock.patch.object(sbx, "inspect", return_value={"state": "running"}), \
                mock.patch.object(tools, "find", return_value=found):
            self.assertEqual([c.status for c in tool_checks.checks(profile)], [FAIL, FAIL, PASS])
        with mock.patch.object(sbx, "inspect", return_value={"state": "stopped"}):
            self.assertEqual({c.status for c in tool_checks.checks(profile)}, {SKIPPED})


if __name__ == "__main__":
    unittest.main()
