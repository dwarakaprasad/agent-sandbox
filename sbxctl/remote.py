"""Run Claude Code's Remote Control server unattended inside a sandbox.

The server needs a terminal, so it runs in a tmux session. That session is the
only record of it: its state is always read from there.
"""

import re
import shlex
import sys
import time
from dataclasses import dataclass

from . import claude, config, lifecycle, sbx
from .log import info

SESSION = "sbxctl-remote"
START_SECONDS = 60
MODES = ("same-dir", "worktree", "session")

# Claude asks these once and remembers the answers. They are the user's to answer.
_QUESTIONS = ("Trust this folder?", "Enable Remote Control?")

_STATUS = f"""
if ! tmux has-session -t ={SESSION} 2>/dev/null; then echo absent; exit; fi
tmux display-message -p -t ={SESSION}: '#{{pane_dead}} #{{pane_dead_status}}|#{{@directory}}|#{{@mode}}|#{{@capacity}}'
pid=$(tmux display-message -p -t ={SESSION}: '#{{pane_pid}}')
basename "$(readlink -f "/proc/$pid/exe" 2>/dev/null)"
basename "$(readlink -f "$(command -v claude)")"
tmux capture-pane -p -J -t ={SESSION}:
"""


@dataclass(frozen=True)
class Server:
    state: str  # stopped, asking, starting, connected, reconnecting or ended
    directory: str = ""
    mode: str = ""
    capacity: str = ""
    exit_code: str = ""
    url: str = ""
    version: str = ""
    installed: str = ""
    output: str = ""


def read(name):
    text = sbx.run_script(name, _STATUS, timeout=60)
    lines = text.splitlines()
    if lines[:1] == ["absent"]:
        return Server("stopped")
    if len(lines) < 3 or lines[0].count("|") != 3:
        raise lifecycle.LifecycleError(f"could not read the state of Remote Control in {name}")
    pane, directory, mode, capacity = lines[0].split("|")
    dead, _, code = pane.partition(" ")
    screen = [line.strip() for line in lines[3:] if line.strip()]
    output = "\n".join(screen)
    links = re.findall(r"https://claude\.ai/code\S+", output)
    if dead == "1":
        state = "ended"
    elif links:
        # The line above the capacity starts with a tick while connected.
        state = "connected" if any("✔" in line for line in screen) else "reconnecting"
    elif any(question in output for question in _QUESTIONS):
        state = "asking"
    else:
        state = "starting"
    return Server(state, directory, mode, capacity, code, links[-1] if links else "", lines[1], lines[2], output)


def _wait(name, wanted, seconds):
    deadline = time.monotonic() + seconds
    while True:
        server = read(name)
        if server.state in wanted or time.monotonic() > deadline:
            return server
        time.sleep(1)


def _reason(server):
    skip = (*_QUESTIONS, "https://", "Capacity:", "space to show", "Pane is dead")
    lines = [line for line in server.output.splitlines() if not any(text in line for text in skip)]
    code = f" (exit {server.exit_code})" if server.exit_code else ""
    return f"{lines[-1] if lines else 'no message'}{code}"


def _let_user_answer(name):
    """Show the server's own questions in this terminal, then return by itself."""
    info("Claude Code has a question about this folder or about Remote Control. Answer it below; "
         "this returns by itself once the server is running.")
    time.sleep(2)
    watcher = f"""
(for _ in $(seq 300); do
  sleep 1
  if [ "$(tmux display-message -p -t ={SESSION}: '#{{pane_dead}}')" != 0 ] ||
      tmux capture-pane -p -J -t ={SESSION}: | grep -q 'https://claude.ai/code'; then break; fi
done
tmux detach-client -s ={SESSION}) >/dev/null 2>&1 &
exec tmux attach-session -t ={SESSION}
"""
    sbx.interactive(name, ["bash", "-c", watcher])


def options(profile, mode=None, capacity=None):
    settings = profile.get("remote_control", {})
    mode = mode or settings.get("spawn", "same-dir")
    if mode == "session":
        if capacity is not None:
            raise config.ConfigError("--capacity cannot be used with session mode, which serves one session")
        return mode, None
    return mode, capacity or settings.get("capacity", 5)


def _check_repository(name, directory):
    script = f"""
if git -C {shlex.quote(directory)} rev-parse --git-dir >/dev/null 2>&1; then echo yes; exit; fi
cd {lifecycle.WORKSPACE} && for d in */; do [ ! -e "$d/.git" ] || echo "${{d%/}}"; done
"""
    found = sbx.run_script(name, script, timeout=60).split("\n")
    if found[0] != "yes":
        choices = ", ".join(line for line in found if line) or "none"
        raise lifecycle.LifecycleError(
            f"worktree mode needs a Git repository, and {directory} is not one. "
            f"Choose one with --workdir. Repositories here: {choices}")


def start(profile, override=None, mode=None, capacity=None):
    name = lifecycle.name_of(profile)
    mode, capacity = options(profile, mode, capacity)
    if lifecycle.require(name).get("state") != "running":
        lifecycle.start(name)
    directory = lifecycle.existing_workdir(profile, override)
    server = read(name)
    if server.state == "ended":
        sbx.run_script(name, f"tmux kill-session -t ={SESSION}", timeout=30)
    elif server.state != "stopped":
        raise lifecycle.LifecycleError(
            f"Remote Control already runs in {server.directory} ({server.mode}); run sbxctl remote stop first")
    if mode == "worktree":
        _check_repository(name, directory)
    if claude.status(name)[0] != "claude.ai":
        raise lifecycle.LifecycleError("Claude Code is not signed in with claude.ai; run sbxctl login first")

    command = ["claude", "remote-control", "--name", name, "--spawn", mode]
    if capacity:
        command += ["--capacity", str(capacity)]
    # A login shell, so that sessions get the same environment as sbxctl connect.
    inner = f"bash -lc {shlex.quote('exec ' + shlex.join(command))}"
    sbx.run_script(name, f"""
set -e
tmux new-session -d -s {SESSION} -x 220 -y 60 -c {shlex.quote(directory)} {shlex.quote("exec " + inner)} \\; \\
  set-option -t ={SESSION}: remain-on-exit on \\; \\
  set-option -t ={SESSION}: @directory {shlex.quote(directory)} \\; \\
  set-option -t ={SESSION}: @mode {mode} \\; \\
  set-option -t ={SESSION}: @capacity {capacity or 1}
""", timeout=60)
    info(f"{name}: starting Remote Control in {directory} ({mode})")

    server = _wait(name, ("connected", "ended", "asking"), START_SECONDS)
    if server.state == "asking":
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            stop(profile)
            raise lifecycle.LifecycleError(
                "Claude Code asks once whether to trust this folder and enable Remote Control. "
                "Run this command in a terminal to answer; later starts need no answer")
        _let_user_answer(name)
        server = _wait(name, ("connected", "ended"), START_SECONDS)
    if server.state == "ended":
        sbx.run_script(name, f"tmux kill-session -t ={SESSION}", timeout=30)
        raise lifecycle.LifecycleError(f"Remote Control did not start: {_reason(server)}")
    if server.state != "connected":
        raise lifecycle.LifecycleError("Remote Control has not connected yet; check with sbxctl remote status")
    return server


def stop(profile):
    """End the server the documented way, with Ctrl+C. Returns False if none ran."""
    name = lifecycle.name_of(profile)
    if lifecycle.require(name).get("state") != "running":
        return False
    server = read(name)
    if server.state == "stopped":
        return False
    if server.state != "ended":
        sbx.run_script(name, f"tmux send-keys -t ={SESSION}: C-c", timeout=30)
        if _wait(name, ("ended",), 20).state != "ended":
            raise lifecycle.LifecycleError("Remote Control did not stop within 20 seconds; it was left running")
    sbx.run_script(name, f"tmux kill-session -t ={SESSION}", timeout=30)
    return True


def describe(server):
    """Rows for sbxctl remote status."""
    rows = [["remote control", server.state]]
    if server.state == "stopped":
        return rows
    limit = "" if server.mode == "session" else f", up to {server.capacity} sessions"
    rows += [["directory", server.directory], ["mode", server.mode + limit]]
    if server.url and server.state != "ended":
        rows.append(["open", server.url])
    if server.state == "ended":
        rows.append(["reason", _reason(server)])
    elif re.match(r"\d", server.version):
        newer = server.installed != server.version
        rows.append(["claude", server.version + (
            f" ({server.installed} is installed; stop and start to use it)" if newer else "")])
    return rows
