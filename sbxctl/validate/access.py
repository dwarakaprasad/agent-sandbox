"""Every way into the sandbox works and finds the same tools."""

import re
import shlex

from . import FAIL, PASS, PENDING, SKIPPED, Check
from .. import lifecycle, sbx

AREA = "Access"

_COMMANDS = {"python": "python3"}
_NOT_COMMANDS = {"pip", "docker-engine", "docker-compose", "docker-buildx", "oh-my-zsh"}


def _probe(tools):
    commands = " ".join(shlex.quote(_COMMANDS.get(tool, tool)) for tool in tools if tool not in _NOT_COMMANDS)
    # Plain sh syntax, because Bash, Zsh and sh all run it.
    return (f'echo SBXCTL-BEGIN; for c in {commands or "sh"}; do echo "$c=$(/usr/bin/env which "$c")"; done; '
            'echo "JAVA_HOME=$JAVA_HOME"; echo "PROXY=$HTTPS_PROXY"; echo SBXCTL-END')


def _between(output):
    """What the probe printed, without banners a shell may add around it."""
    lines = [line.strip() for line in output.splitlines()]
    if "SBXCTL-BEGIN" not in lines or "SBXCTL-END" not in lines:
        return None
    return lines[lines.index("SBXCTL-BEGIN") + 1:lines.index("SBXCTL-END")]


def _compare(title, reference, action):
    try:
        found = _between(action())
    except sbx.SbxError as exc:
        return Check(AREA, title, FAIL, str(exc).splitlines()[-1])
    if found is None:
        return Check(AREA, title, FAIL, "the shell did not finish")
    different = [line for line in found if line not in reference]
    missing = [line for line in found if line.endswith("=") and not line.startswith(("JAVA_HOME", "PROXY"))]
    if different or missing or len(found) != len(reference):
        return Check(AREA, title, FAIL, "differs: " + ", ".join(different or missing))
    return Check(AREA, title, PASS)


def _workdir(profile, name):
    directory = lifecycle.workdir(profile)
    exists = sbx.has_directory(name, directory)
    return Check(AREA, "working directory exists", PASS if exists else FAIL, directory)


def checks(profile):
    name = lifecycle.name_of(profile)
    titles = ["working directory exists", "Bash", "Bash login", "Zsh", "Zsh interactive", "SSH", "SSH opens Zsh"]
    if (sbx.inspect(name) or {}).get("state") != "running":
        return [Check(AREA, title, SKIPPED, "the sandbox is not running") for title in titles]
    probe = _probe(profile.get("tools", {}))
    try:
        results = [_workdir(profile, name)]
        reference = _between(sbx.execute(name, ["bash", "-c", probe])) or []
    except sbx.SbxError as exc:
        return [Check(AREA, "sandbox runs commands", FAIL, str(exc).splitlines()[-1])]
    routes = [("Bash", ["bash", "-c"]), ("Bash login", ["bash", "-lc"])]
    if "shell" in profile:
        routes += [("Zsh", ["zsh", "-c"]), ("Zsh interactive", ["zsh", "-lic"])]
    for title, command in routes:
        results.append(_compare(title, reference, lambda command=command: sbx.execute(name, [*command, probe])))

    if not sbx.ssh_ready(name):
        results.append(Check(AREA, "SSH", PENDING, "run once on this machine: sbx setup ssh"))
        return results
    results.append(_compare("SSH", reference, lambda: sbx.ssh(name, probe)))
    try:
        if "shell" in profile:
            shell = sbx.ssh(name, 'echo "zsh=<$ZSH_VERSION>"', interactive=True)
            started = re.search(r"zsh=<[0-9]", shell) is not None
            broken = "character not in range" in shell
            results.append(Check(AREA, "SSH opens Zsh", PASS if started and not broken else FAIL,
                                 "the theme needs a UTF-8 language setting" if broken else ""))
        # Asks for forwarding on purpose: the sandbox side must refuse it.
        agent = sbx.ssh(name, 'echo "agent=[$SSH_AUTH_SOCK]"', forward_agent=True)
        results.append(Check("Isolation", "SSH agent forwarding is refused", PASS if "agent=[]" in agent else FAIL))
    except sbx.SbxError as exc:
        results.append(Check(AREA, "SSH commands", FAIL, str(exc).splitlines()[-1]))
    return results
