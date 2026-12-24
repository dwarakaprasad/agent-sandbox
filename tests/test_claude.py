import contextlib
import io
import json
import unittest
from unittest import mock

from sbxctl import claude, lifecycle, sbx
from sbxctl.validate import FAIL, PASS, PENDING, SKIPPED
from sbxctl.validate import claude as checks

PROFILE = {"sandbox": {"name": "box"}, "tools": {"claude": "present"}}
SAFE, REAL = "sk-ant-oat01-proxy-managed", "sk-ant-oat01-realrealreal"


def answer(method="claude.ai", token=SAFE):
    status = {"loggedIn": method is not None, "authMethod": method}
    file = json.dumps({"claudeAiOauth": {"accessToken": token, "expiresAt": 1}}) if token else ""
    return json.dumps(status) + "\nSBXCTL-FILE\n" + file


class ClaudeTest(unittest.TestCase):
    def validate(self, status, reply="Ready"):
        with mock.patch.object(sbx, "inspect", return_value={"state": "running"}), \
                mock.patch.object(sbx, "run_script", side_effect=[status, reply]):
            return [check.status for check in checks.checks(PROFILE)]

    def test_validation(self):
        self.assertEqual(self.validate(answer()), [PASS, PASS, PASS])
        self.assertEqual(self.validate(answer(), reply="no"), [PASS, PASS, FAIL])
        self.assertEqual(self.validate(answer(), reply=sbx.SbxError("boom")), [PASS, PASS, FAIL])
        self.assertEqual(self.validate(answer(token=REAL)), [PASS, FAIL, PASS])
        self.assertEqual(self.validate(answer(None, None)), [PENDING, PASS, SKIPPED])
        self.assertEqual(self.validate(answer("api_key")), [FAIL, PASS, SKIPPED])
        self.assertEqual(self.validate("garbage"), [FAIL])

    def login(self, *statuses):
        with mock.patch.object(lifecycle, "require", return_value={"state": "running"}), \
                mock.patch.object(sbx, "run_script", side_effect=statuses), \
                mock.patch.object(sbx, "interactive") as interactive, \
                contextlib.redirect_stderr(io.StringIO()):
            try:
                claude.login(PROFILE)
            finally:
                self.asked = interactive.called

    def test_login_only_asks_when_needed(self):
        self.login(answer())
        self.assertFalse(self.asked)
        self.login(answer(None, None), answer())
        self.assertTrue(self.asked)

    def test_login_refuses_a_real_token_or_another_method(self):
        for statuses in [(answer(token=REAL),) * 2, (answer("api_key"),) * 2, (answer(None, None),) * 2]:
            with self.subTest(statuses[0]), self.assertRaises(lifecycle.LifecycleError):
                self.login(*statuses)


if __name__ == "__main__":
    unittest.main()
