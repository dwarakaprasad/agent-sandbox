import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sbxctl import config, lifecycle, sbx, validate
from sbxctl.validate import sandbox as sandbox_checks

SKILLS = {"container_target": lifecycle.SKILLS_MOUNT, "host_path": "/x/agent-skills", "read_only": True}
RUNNING = {"state": "running", "host_mounts": [SKILLS], "runtime_mounts": []}
PROFILE = {"sandbox": {"name": "box", "kit": "claude", "cpus": 2, "memory": "2g"}}


class UnsavedWorkTest(unittest.TestCase):
    """Runs the real check against real Git repositories in a temporary home."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.home = self.root / "home"
        self.workspace = self.home / "workspace"
        self.workspace.mkdir(parents=True)
        self.repo = self.workspace / "project"
        origin = self.root / "origin.git"
        self.git("init", "-q", "--bare", "-b", "main", origin, cwd=self.root)
        self.git("clone", "-q", origin, self.repo, cwd=self.root)
        self.commit(self.repo, "first")
        self.git("push", "-q", "origin", "HEAD:main")
        self.git("fetch", "-q")

    def git(self, *args, cwd=None):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *map(str, args)],
            cwd=cwd or self.repo, check=True, capture_output=True,
        )

    def commit(self, repo, name):
        (repo / name).write_text(name)
        self.git("add", ".", cwd=repo)
        self.git("commit", "-qm", name, cwd=repo)

    def check(self):
        def run_script(_name, script):
            result = subprocess.run(
                ["bash", "-s"], input=script.replace("/home/agent", str(self.home)),
                capture_output=True, text=True,
            )
            if result.returncode:
                raise sbx.SbxError(result.stderr)
            return result.stdout

        with mock.patch.object(sbx, "run_script", side_effect=run_script):
            return [line.replace(f"{self.home}/", "") for line in lifecycle.unsaved_work("box")]

    def test_pushed_work_is_safe_to_delete(self):
        self.assertEqual(self.check(), [])

    def test_finds_each_kind_of_unsaved_work(self):
        def untracked():
            (self.repo / "new file").write_text("x")

        def stash():
            (self.repo / "first").write_text("changed")
            self.git("stash")

        def other_branch():
            self.git("checkout", "-qb", "feature")
            self.commit(self.repo, "second")
            self.git("checkout", "-q", "-")

        def detached():
            self.git("checkout", "-q", "--detach")
            self.commit(self.repo, "second")

        for change, expected in [
            (untracked, "uncommitted changes"), (stash, "stashed changes"),
            (other_branch, "commits that were never pushed"), (detached, "commits that were never pushed"),
        ]:
            with self.subTest(change.__name__):
                self.setUp()
                change()
                self.assertEqual(self.check(), [f"workspace/project: {expected}"])

    def test_finds_work_in_a_worktree_outside_the_home_folder(self):
        tree = self.root / "elsewhere"
        self.git("worktree", "add", "-q", "--detach", tree)
        (tree / "new").write_text("x")
        self.assertEqual(self.check(), [f"{tree}: uncommitted changes"])

    def test_finds_files_outside_any_repository(self):
        (self.workspace / "notes.txt").write_text("x")
        (self.workspace / "empty").mkdir()
        self.assertEqual(self.check(), ["workspace/notes.txt: not in a Git repository"])

    def test_new_repository_without_commits(self):
        fresh = self.workspace / "fresh"
        self.git("init", "-q", fresh)
        self.assertEqual(self.check(), [])
        (fresh / "file").write_text("x")
        self.assertEqual(self.check(), ["workspace/fresh: uncommitted changes"])

    def test_broken_repository_stops_the_check(self):
        (self.repo / ".git" / "HEAD").write_text("broken")
        with self.assertRaises(lifecycle.LifecycleError):
            self.check()

    def test_incomplete_output_is_not_trusted(self):
        with mock.patch.object(sbx, "run_script", return_value=""):
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.unsaved_work("box")


class DeleteTest(unittest.TestCase):
    def delete(self, answer="box", details=RUNNING, work=(), **options):
        """Return whether the sandbox was removed."""
        unsaved = {"side_effect": work} if isinstance(work, Exception) else {"return_value": list(work)}
        with mock.patch.object(sbx, "inspect", return_value=details), \
                mock.patch.object(lifecycle, "unsaved_work", **unsaved), \
                mock.patch.object(sbx, "remove") as remove, \
                mock.patch.object(sbx, "stop") as self.stop, \
                mock.patch("builtins.input", side_effect=[answer] if answer is not None else EOFError), \
                contextlib.redirect_stderr(io.StringIO()):
            try:
                lifecycle.delete("box", **options)
            except lifecycle.LifecycleError:
                self.assertFalse(remove.called)
            return remove.called

    def test_deletes_only_with_confirmation_and_no_unsaved_work(self):
        self.assertTrue(self.delete())
        self.assertFalse(self.delete(answer="yes"))
        self.assertFalse(self.delete(answer=None))
        self.assertFalse(self.delete(work=["project: uncommitted changes"]))
        self.assertFalse(self.delete(work=lifecycle.LifecycleError("could not check")))

    def test_discard_work_still_needs_confirmation(self):
        self.assertTrue(self.delete(work=["x"], discard_work=True))
        self.assertFalse(self.delete(answer="", work=["x"], discard_work=True))

    def test_refuses_a_sandbox_with_host_folders(self):
        details = {**RUNNING, "host_mounts": [{"container_target": "/src", "host_path": "/src"}]}
        self.assertFalse(self.delete(details=details, discard_work=True))

    def test_stopped_sandbox_is_stopped_again_after_refusal(self):
        self.delete(details={**RUNNING, "state": "stopped"}, work=["x"])
        self.stop.assert_called_once_with("box")


class CreateTest(unittest.TestCase):
    def test_refuses_an_existing_name(self):
        with mock.patch.object(sbx, "names", return_value=["box"]), mock.patch.object(sbx, "create") as create:
            with self.assertRaises(lifecycle.LifecycleError):
                lifecycle.create(PROFILE)
        create.assert_not_called()


class WorkdirTest(unittest.TestCase):
    def test_choice(self):
        one, two = {"repositories": ["o/a"]}, {"repositories": ["o/a", "o/b"]}
        for settings, override, expected in [
            (one, None, "/a"), (two, None, ""), ({}, None, ""), (two, "b/src", "/b/src"),
            ({**two, "workdir": "b"}, None, "/b"), ({**two, "workdir": "b"}, ".", ""),
        ]:
            with self.subTest(settings=settings, override=override):
                self.assertEqual(lifecycle.workdir({"workspace": settings}, override), lifecycle.WORKSPACE + expected)
        for bad in ["../x", "/etc", ""]:
            with self.subTest(bad), self.assertRaises(config.ConfigError):
                lifecycle.workdir({}, bad)


class ValidateTest(unittest.TestCase):
    def statuses(self, details, **run):
        with mock.patch.object(sbx, "inspect", return_value=details), \
                mock.patch.object(sbx, "run_script", **run) as script:
            statuses = [check.status for check in sandbox_checks.checks(PROFILE)]
        return statuses, script.called

    def test_reports_what_happened(self):
        P, F, S = validate.PASS, validate.FAIL, validate.SKIPPED
        self.assertEqual(self.statuses(RUNNING, return_value="usable\n"), ([P, P, P], True))
        self.assertEqual(self.statuses(RUNNING, return_value=""), ([P, P, F], True))
        self.assertEqual(self.statuses(RUNNING, side_effect=sbx.SbxError("x")), ([P, P, F], True))
        writable_skills = {**RUNNING, "host_mounts": [{**SKILLS, "read_only": False}]}
        self.assertEqual(self.statuses(writable_skills, return_value="usable")[0], [P, F, P])
        # Running a script would start a stopped sandbox, so it must not happen.
        self.assertEqual(self.statuses({**RUNNING, "state": "stopped"}), ([F, P, S], False))


if __name__ == "__main__":
    unittest.main()
