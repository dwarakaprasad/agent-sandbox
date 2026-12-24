"""Install the tools a profile asks for and the sandbox lacks, and nothing else."""

import re
import shlex
from pathlib import Path

from .. import capabilities, lifecycle, sbx
from ..log import info

INSTALLERS = Path(__file__).resolve().parent.parent.parent / "installers"

# These accept any version, because the distribution decides which one it has.
_PACKAGES = {
    "python": ["python3", "python3-venv"], "pip": ["python3-pip"], "gcc": ["gcc", "libc6-dev"],
    "g++": ["g++"], "make": ["make"], "git": ["git"], "gh": ["gh"], "bash": ["bash"], "zsh": ["zsh"],
    "curl": ["curl", "ca-certificates"], "wget": ["wget"], "jq": ["jq"], "unzip": ["unzip"], "tmux": ["tmux"],
}
# Tool -> (installer, the versions it can install)
_ANY = r"present|(>=)?\d+(\.\d+)*"
_SCRIPTS = {
    "java": ("java.sh", r"present|\d+"),
    "node": ("node.sh", _ANY),
    "go": ("go.sh", _ANY),
    "uv": ("uv.sh", r"present|>=.*|\d+\.\d+\.\d+"),
    "oh-my-zsh": ("oh-my-zsh.sh", "present"),
    "claude": ("claude.sh", r">=.*|\d+\.\d+\.\d+"),
}
_WITH_NODE = {"npm", "npx"}
_HOSTS = {
    "node": ["nodejs.org"],
    "go": ["go.dev", "dl.google.com"],
    "uv": ["github.com", "release-assets.githubusercontent.com"],
    "oh-my-zsh": ["github.com"],
    "claude": ["downloads.claude.ai"],
}

INSTALL, REPLACE, CONFLICT, KEEP = "install", "replace", "needs approval", "keep"


def find(name, required):
    output = sbx.run_script(name, capabilities.probe_script(required), timeout=180)
    return capabilities.compare(capabilities.parse_probe(output, required), required)


def action(result, approved=()):
    if result.status == capabilities.OK:
        return KEEP
    if result.status == capabilities.MISSING:
        return INSTALL
    # The image's Claude Code is always behind, and updating is its normal way of working.
    if result.tool in approved or (result.tool == "claude" and result.required.startswith(">=")):
        return REPLACE
    return CONFLICT


def _unsupported(result):
    if result.tool in _WITH_NODE:
        return result.required != capabilities.PRESENT
    if result.tool in _PACKAGES:
        return result.required != capabilities.PRESENT
    if result.tool in _SCRIPTS:
        if result.tool == "claude" and result.status == capabilities.MISSING:
            return True  # comes with the claude kit
        return re.fullmatch(_SCRIPTS[result.tool][1], result.required) is None
    return True  # Docker and its plugins belong to the image


def _install(name, script, arguments):
    # Reading the whole block first keeps commands from consuming the script itself.
    text = (INSTALLERS / script).read_text(encoding="utf-8")
    sbx.run_script(name, f"set -euo pipefail\nset -- {shlex.join(arguments)}\n{{\n{text}\n}} </dev/null\n", timeout=900)


def apply(profile, approved=()):
    name, required = lifecycle.name_of(profile), profile.get("tools", {})
    results = find(name, required)
    todo = [result for result in results if action(result, approved) != KEEP]
    if not todo:
        info(f"{name}: all {len(results)} tools already match")
        return

    # Settle everything that could stop the step before changing anything.
    impossible = [f"{r.tool} {r.required}" for r in todo if _unsupported(r)]
    if impossible:
        raise lifecycle.LifecycleError(
            f"sbxctl cannot install: {', '.join(impossible)}. Choose a kit image that has them, or change [tools]")
    conflicts = [result for result in todo if action(result, approved) == CONFLICT]
    if conflicts:
        raise lifecycle.LifecycleError(
            "these tools have a different version than the profile asks for:\n"
            + "".join(f"  {r.tool}: has {r.version}, profile asks for {r.required}\n" for r in conflicts)
            + "No tool was changed. To replace them, run provision again with: "
            + " ".join(f"--approve-replace {r.tool}" for r in conflicts))

    wanted = {result.tool: result for result in todo}
    hosts = dict.fromkeys(host for tool in wanted for host in _HOSTS.get(tool, []))
    blocked = [host for host in hosts if not sbx.host_allowed(name, host)]
    if blocked:
        raise lifecycle.LifecycleError(
            f"installing needs network access to: {', '.join(blocked)}. Nothing was installed. "
            "Add them to allow under [network] in the profile, then run provision again")
    packages = [package for tool in wanted for package in _PACKAGES.get(tool, [])]
    if packages:
        info(f"{name}: installing {', '.join(tool for tool in wanted if tool in _PACKAGES)}")
        _install(name, "apt.sh", packages)
    if _WITH_NODE & wanted.keys() and "node" not in wanted:
        _install(name, "apt.sh", ["npm"])
    for tool, (script, _) in _SCRIPTS.items():
        if tool in wanted:
            info(f"{name}: {action(wanted[tool], approved)} {tool} ({wanted[tool].required})")
            _install(name, script, [wanted[tool].required])

    after = {result.tool: result for result in find(name, required)}
    wrong = [r.tool for r in after.values() if r.status != capabilities.OK]
    if wrong:
        raise lifecycle.LifecycleError(f"still missing or at the wrong version after installing: {', '.join(wrong)}")
    info(f"{name}: ready: " + ", ".join(f"{tool} {after[tool].version}" for tool in wanted))
