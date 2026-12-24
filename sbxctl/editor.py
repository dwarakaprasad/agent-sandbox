"""Open a sandbox in a VS Code that is separate from the user's own.

VS Code passes the GitHub login of the window to extensions on the remote side,
which would put a personal token inside the sandbox. This instance has its own
data folder, so it starts without any login. The user's own VS Code is not used
and not changed.
"""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import lifecycle, sbx
from .log import info
from .steps import vscode
from .validate import FAIL
from .validate import vscode as vscode_checks

REMOTE_SSH = "ms-vscode-remote.remote-ssh"
CONNECT_SECONDS = 180

WARNING = (
    "WARNING: do not sign in to GitHub in this VS Code window. VS Code would copy your personal token into "
    "the sandbox, where anything running can read it. Git and gh already use the bot without it."
)

# Written once; after that the file belongs to the user. Copilot needs the GitHub
# login that must not be used here, so VS Code is told not to offer it.
_FIRST_SETTINGS = {"chat.disableAIFeatures": True}


def folder():
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "sbxctl" / "vscode"


def _command():
    program = shutil.which("code")
    if not program:
        raise lifecycle.LifecycleError("VS Code's code command was not found on this machine")
    return [program, "--user-data-dir", str(folder() / "data"), "--extensions-dir", str(folder() / "extensions")]


def _run(arguments, timeout):
    try:
        done = subprocess.run([*_command(), *arguments], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        raise lifecycle.LifecycleError("VS Code did not answer in time") from None
    if done.returncode != 0:
        raise lifecycle.LifecycleError(f"VS Code failed (exit {done.returncode}): {done.stderr.strip()}")
    return done.stdout


def _prepare():
    folder().mkdir(parents=True, exist_ok=True, mode=0o700)
    settings = folder() / "data" / "User" / "settings.json"
    if not settings.exists():
        settings.parent.mkdir(parents=True, exist_ok=True)
        settings.write_text(json.dumps(_FIRST_SETTINGS, indent=2) + "\n", encoding="utf-8")
    if REMOTE_SSH not in _run(["--list-extensions"], timeout=60).lower().split():
        info("setting up the separate VS Code for sandboxes (first time only)")
        _run(["--install-extension", REMOTE_SSH], timeout=300)


def _wait_for_server(name):
    deadline = time.monotonic() + CONNECT_SECONDS
    while vscode.installed_extensions(name) is None:
        if time.monotonic() > deadline:
            raise lifecycle.LifecycleError(
                "VS Code has not connected yet; look for a question or an error in its window. "
                "Once it has connected, run the same command again")
        time.sleep(3)


def open_sandbox(profile, override=None):
    name = lifecycle.name_of(profile)
    if lifecycle.require(name).get("state") != "running":
        lifecycle.start(name)
    if not sbx.ssh_ready(name):
        raise lifecycle.LifecycleError("this machine cannot reach sandboxes over SSH yet; run once: sbx setup ssh")
    directory = lifecycle.existing_workdir(profile, override)
    _prepare()
    vscode.apply_settings(profile)
    info(WARNING)
    _run(["--new-window", "--remote", f"ssh-remote+{name}.sbx", directory], timeout=60)
    info(f"{name}: VS Code is opening {directory}")
    _wait_for_server(name)
    if "vscode" in profile:
        vscode.install_extensions(profile)
    check = vscode_checks.personal_token(name)
    if check.status == FAIL:
        raise lifecycle.LifecycleError(check.detail)
    info(f"{name}: VS Code is ready")
