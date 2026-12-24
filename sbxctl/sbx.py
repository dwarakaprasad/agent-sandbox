"""The only module that calls the sbx command line."""

import json
import re
import shlex
import subprocess

from .log import redact


class SbxError(Exception):
    pass


def _run(args, timeout, stdin=None, accept=(0,)):
    command = ["sbx", "--no-input", *args]
    try:
        result = subprocess.run(
            command,
            input=stdin if stdin is not None else "",
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
        )
    except FileNotFoundError:
        raise SbxError("sbx is not installed or not on PATH") from None
    except subprocess.TimeoutExpired:
        raise SbxError(f"sbx {args[0]} did not finish within {timeout}s") from None
    if result.returncode not in accept:
        detail = redact((result.stderr or result.stdout).strip())
        raise SbxError(f"sbx {args[0]} failed (exit {result.returncode}): {detail}")
    return result.stdout


def names():
    return _run(["ls", "--quiet"], timeout=60).split()


def builtin_kits():
    """Kit names this sbx version ships, read from its own help text."""
    match = re.search(r"Available agents: *(.+)", _run(["create", "--help"], timeout=30))
    if not match:
        raise SbxError("could not find the list of built-in kits in the sbx help text")
    return [name.strip() for name in match.group(1).split(",")]


def inspect(name):
    """Details of one sandbox, or None if it does not exist."""
    if name not in names():
        return None
    return json.loads(_run(["inspect", name, "--json"], timeout=60))


def create(name, kit, cpus, memory, template=None):
    """Create a sandbox. No path is ever passed, so no host folder is mounted."""
    image = ["--template", template] if template else []
    _run(
        ["create", "--name", name, "--cpus", str(cpus), "--memory", memory, *image, kit],
        timeout=1200,
    )


def start(name):
    """Start a sandbox and keep it running without a session."""
    _run(["run", "--detach", "--name", name], timeout=300)


def stop(name):
    _run(["stop", name], timeout=120)


def has_directory(name, path):
    script = f"if [ -d {shlex.quote(path)} ]; then echo yes; else echo no; fi"
    return run_script(name, script, timeout=120).strip() == "yes"


def shell(name, directory):
    """Open an interactive shell and return its exit code."""
    login = "command -v zsh >/dev/null && exec zsh -l; exec bash -l"
    return subprocess.call(["sbx", "exec", "-it", "--workdir", directory, name, "sh", "-c", login])


def run_script(name, script, timeout=300):
    """Run a Bash script inside the sandbox and return its output."""
    return _run(["exec", "-i", name, "bash", "-s"], timeout=timeout, stdin=script)


def interactive(name, command):
    """Run a command that the user answers in this terminal."""
    return subprocess.call(["sbx", "exec", "-it", name, *command])


def execute(name, command, timeout=60):
    """Run one command inside the sandbox and return its output."""
    return _run(["exec", name, *command], timeout=timeout)


def ssh_ready(name):
    """Whether this machine's SSH client knows how to reach sandboxes."""
    try:
        found = subprocess.run(["ssh", "-G", f"{name}.sbx"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return re.search(r"^proxycommand .*sbx.* ssh proxy", found.stdout, re.M) is not None


def ssh(name, command, forward_agent=False, interactive=False, timeout=60):
    """Run a command over SSH and return its output.

    With interactive, open a login shell as a person would and type the command.
    """
    options = ["-tt" if interactive else "-T", "-o", "BatchMode=yes", *(["-A"] if forward_agent else [])]
    typed = f"{command}\nexit\n" if interactive else ""
    try:
        done = subprocess.run(["ssh", *options, f"{name}.sbx", *([] if interactive else [command])], input=typed,
                              capture_output=True, text=True, errors="replace", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        raise SbxError(f"SSH to {name}.sbx did not finish") from None
    if done.returncode != 0:
        raise SbxError(f"SSH to {name}.sbx failed (exit {done.returncode}): {redact(done.stderr.strip())}")
    return done.stdout


def secrets(name=None):
    """Services with a stored secret, for one sandbox or for all of them."""
    scope = ["--sandbox", name] if name else ["--global"]
    listed = json.loads(_run(["secret", "ls", "--json", *scope], timeout=60))["secrets"] or []
    wanted = name or "global"
    return {item["name"] for item in listed if item["type"] == "service" and item["scope"] == wanted}


def set_secret(name, service, command, refresh):
    """Store the command that fetches a credential, for this sandbox only."""
    _run(["secret", "set", service, "--sandbox", name, "--command", command, "--refresh", refresh, "--force"],
         timeout=120)


def remove_secret(name, service):
    _run(["secret", "rm", service, "--sandbox", name, "--force"], timeout=60)


def network_rules(name):
    """Rules added to this sandbox, leaving out the kit's and machine-wide ones."""
    rules = json.loads(_run(["policy", "ls", "--type", "network", "--json"], timeout=60))["rules"] or []
    return [rule for rule in rules if rule.get("scope") == f"sandbox:{name}"
            and rule.get("editable") and rule.get("provenance", {}).get("created_via") == "added"]


def host_allowed(name, host):
    """Whether this sandbox may connect to the host. sbx exits with 1 when it may not."""
    answer = _run(["policy", "check", "network", "--json", "--sandbox", name, host], timeout=60, accept=(0, 1))
    try:
        return json.loads(answer)["allowed"]
    except (ValueError, KeyError):
        raise SbxError(f"could not check network access to {host}") from None


def add_network_rule(name, decision, host):
    _run(["policy", decision, "network", host, "--sandbox", name], timeout=60)


def remove_network_rule(name, rule_id):
    _run(["policy", "rm", "network", "--id", rule_id, "--sandbox", name, "--force"], timeout=60)


def skills():
    """Names in Docker's shared skills store."""
    return json.loads(_run(["skills", "ls", "--json"], timeout=60))["skills"] or []


def add_skills(repo, names):
    """Without --force, sbx refuses to replace a skill that is already there."""
    _run(["skills", "add", repo, *(part for name in names for part in ("--skill", name))], timeout=300)


def update_skills(names):
    _run(["skills", "update", *names], timeout=300)


def remove_skills(names):
    _run(["skills", "rm", "--force", *names], timeout=60)


def remove(name):
    """Remove one sandbox without asking. Callers handle confirmation."""
    _run(["rm", "--force", name], timeout=300)
