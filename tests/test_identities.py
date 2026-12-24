import base64
import contextlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sbxctl import cli, config, github_app, identities, token_helper

PROJECT = Path(__file__).resolve().parent.parent


class IdentityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.key = Path(folder.name) / "app.pem"
        subprocess.run(["openssl", "genrsa", "-out", cls.key, "2048"], check=True, capture_output=True)
        cls.key.chmod(0o600)

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": folder.name})
        env.start()
        self.addCleanup(env.stop)
        self.folder = Path(folder.name) / "sbxctl"
        self.entry = {"client_id": "Iv23abc", "installation_id": "42", "private_key": str(self.key)}

    def run_cli(self, *args, answers=(), replies=None):
        out, err = io.StringIO(), io.StringIO()

        def call(path, _token, method="GET"):
            reply = replies[path.split("?")[0]]
            if isinstance(reply, Exception):
                raise reply
            return reply

        with mock.patch("builtins.input", side_effect=list(answers)), \
                mock.patch.object(github_app, "call", side_effect=call), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["identity", *args])
        return code, out.getvalue() + err.getvalue()

    def replies(self, *accounts):
        return {
            "/app": {"slug": "my-bot"},
            "/app/installations": [{"id": n, "account": {"login": a}} for n, a in enumerate(accounts, 1)],
            "/app/installations/1/access_tokens": {"token": "ghs_secret"},
            "/app/installations/2/access_tokens": {"token": "ghs_secret"},
        }

    def test_add_list_and_remove(self):
        code, text = self.run_cli("add", "github", "work", answers=["Iv23abc", str(self.key), "2"],
                                  replies=self.replies("one", "two"))
        self.assertEqual(code, 0, text)
        self.assertNotIn("ghs_", text)
        self.assertEqual(identities.get("github", "work")["installation_id"], "2")
        self.assertEqual(identities.file_path().stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.folder.stat().st_mode & 0o777, 0o700)
        self.assertNotIn("PRIVATE KEY", identities.file_path().read_text())
        self.assertIn("my-bot[bot]", self.run_cli("list")[1])
        self.assertEqual(self.run_cli("add", "github", "work")[0], 1)
        self.assertEqual(self.run_cli("remove", "github", "work")[0], 0)
        self.assertEqual(identities.load(), {})
        self.assertTrue(self.key.exists())

    def test_nothing_is_saved_when_github_refuses(self):
        replies = self.replies("one")
        replies["/app/installations/1/access_tokens"] = github_app.GitHubError("GitHub answered 403")
        code, _ = self.run_cli("add", "github", "work", answers=["12345", str(self.key)], replies=replies)
        self.assertEqual(code, 1)
        self.assertFalse(identities.file_path().exists())

    def test_remove_keeps_the_rest_and_refuses_when_used(self):
        for name in ("a", "b"):
            identities.add("github", name, self.entry)
        path = identities.file_path()
        path.write_text("# my note\n" + path.read_text())
        (self.folder / "profiles").mkdir()
        (self.folder / "profiles" / "site.toml").write_text('[identities]\ngithub = "a"\n')
        code, text = self.run_cli("remove", "github", "a")
        self.assertEqual(code, 1)
        self.assertIn("site", text)
        self.assertEqual(self.run_cli("remove", "github", "b")[0], 0)
        self.assertEqual(list(identities.load()["github"]), ["a"])
        self.assertIn("# my note", path.read_text())

    def test_unsafe_files_are_refused(self):
        identities.add("github", "a", self.entry)
        identities.file_path().chmod(0o644)
        with self.assertRaisesRegex(config.ConfigError, "chmod 600"):
            identities.load()
        with tempfile.NamedTemporaryFile(dir=PROJECT, suffix=".pem") as inside, \
                self.assertRaisesRegex(config.ConfigError, "inside the sbxctl project"):
            identities.check_private(inside.name)

    def test_invalid_entries_do_not_echo_the_value(self):
        self.folder.mkdir()
        path = identities.file_path()
        for text in ['[github.a]\nprivate_key = "SECRETVALUE"', '[github.a]\nclient_id = "x"',
                     '[anthropic.a]\nkey = "SECRETVALUE"', 'github = "SECRETVALUE"']:
            path.write_text(text)
            path.chmod(0o600)
            with self.subTest(text), self.assertRaises(config.ConfigError) as caught:
                identities.load()
            self.assertNotIn("SECRETVALUE", str(caught.exception))

    def test_jwt_is_signed_by_the_key(self):
        head, claims, signature = github_app.app_jwt(self.entry).split(".")

        def decode(part):
            return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))

        payload = json.loads(decode(claims))
        self.assertEqual(payload["iss"], "Iv23abc")
        self.assertLessEqual(payload["exp"] - payload["iat"], 600)
        with tempfile.TemporaryDirectory() as folder:
            public, signed = Path(folder) / "pub", Path(folder) / "sig"
            subprocess.run(["openssl", "rsa", "-in", self.key, "-pubout", "-out", public],
                           check=True, capture_output=True)
            signed.write_bytes(decode(signature))
            subprocess.run(["openssl", "dgst", "-sha256", "-verify", public, "-signature", signed],
                           input=f"{head}.{claims}".encode(), check=True, capture_output=True)

    def test_token_helper(self):
        identities.add("github", "a", self.entry)
        args = ["--identities", str(identities.file_path()), "github", "a"]
        out = io.StringIO()
        with mock.patch.object(github_app, "call", return_value={"token": "ghs_new"}) as call, \
                contextlib.redirect_stdout(out):
            self.assertEqual(token_helper.main(args), 0)
            self.assertEqual(out.getvalue(), "ghs_new\n")
            call.reset_mock()
            out.isatty = lambda: True
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(token_helper.main(args), 1)
            call.assert_not_called()

    def test_token_helper_runs_from_any_folder_without_output_on_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run([PROJECT / "bin" / "sbxctl-token", "--identities", f"{folder}/none", "github", "a"],
                                  cwd=folder, env={"PATH": os.environ["PATH"]}, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertIn("identity add", done.stderr)


if __name__ == "__main__":
    unittest.main()
