"""Prepare a sandbox for VS Code over Remote SSH.

Everything here is stored in the sandbox. The user's own VS Code settings are
never changed.
"""

import json
import shlex

from .. import lifecycle, sbx
from ..log import info

_FOLDER = "/home/agent/.vscode-server"
_SETTINGS = f"{_FOLDER}/data/Machine/settings.json"

# Without these, VS Code offers Git the GitHub account signed in on the host.
_GIT = {
    "git.terminalAuthentication": False,
    "git.useIntegratedAskPass": False,
    "github.gitAuthentication": False,
}

_FIND_SERVER = f'server=$(ls -t {_FOLDER}/cli/servers/*/server/bin/code-server 2>/dev/null | head -n 1)\n'


def wanted_settings(profile):
    terminal = {"terminal.integrated.defaultProfile.linux": "zsh"} if "shell" in profile else {}
    return {**_GIT, **terminal}


def read_settings(name):
    text = sbx.run_script(name, f"if [ -e {_SETTINGS} ]; then cat {_SETTINGS}; fi", timeout=60)
    if not text.strip():
        return {}
    try:
        settings = json.loads(text)
    except ValueError:
        settings = None
    if not isinstance(settings, dict):
        raise lifecycle.LifecycleError(
            f"{_SETTINGS} in {name} is not plain JSON, so it was left alone; remove any comments and try again")
    return settings


def _differences(profile):
    current = read_settings(lifecycle.name_of(profile))
    return {key: value for key, value in wanted_settings(profile).items() if current.get(key) != value}, current


def gaps(profile):
    if "vscode" not in profile:
        return []
    changes, _ = _differences(profile)
    return [f"VS Code settings: {', '.join(changes)}"] if changes else []


def apply_settings(profile):
    name = lifecycle.name_of(profile)
    changes, current = _differences(profile)
    if changes:
        text = json.dumps({**current, **changes}, indent=2) + "\n"
        sbx.run_script(name, f"set -e\nmkdir -p $(dirname {_SETTINGS})\nprintf %s {shlex.quote(text)} > {_SETTINGS}\n",
                       timeout=60)
    info(f"{name}: VS Code settings " + ("written" if changes else "already in place"))


def apply(profile):
    """Extensions need VS Code Server, which exists once VS Code has connected."""
    if "vscode" not in profile:
        return
    name = lifecycle.name_of(profile)
    apply_settings(profile)
    if installed_extensions(name) is None:
        info(f"{name}: VS Code extensions are installed by: sbxctl code")
    else:
        install_extensions(profile)


def installed_extensions(name):
    """Lower-case extension IDs, or None while VS Code Server is not installed."""
    output = sbx.run_script(name, _FIND_SERVER + (
        '[ -n "$server" ] || { echo SBXCTL-NONE; exit; }\n"$server" --list-extensions </dev/null 2>/dev/null\n'
    ), timeout=60).split()
    return None if "SBXCTL-NONE" in output else {line.lower() for line in output}


def install_extensions(profile):
    name = lifecycle.name_of(profile)
    present = installed_extensions(name) or set()
    missing = [item for item in profile["vscode"].get("extensions", []) if item.lower() not in present]
    if not missing:
        return
    hosts = ["marketplace.visualstudio.com"]
    for publisher in dict.fromkeys(item.split(".")[0].lower() for item in missing):
        hosts += [f"{publisher}.gallery.vsassets.io", f"{publisher}.gallerycdn.vsassets.io"]
    blocked = [host for host in hosts if not sbx.host_allowed(name, host)]
    if blocked:
        raise lifecycle.LifecycleError(
            f"VS Code extensions need network access to: {', '.join(blocked)}. "
            "Add them to allow under [network] in the profile, then run provision again")
    for extension in missing:
        info(f"{name}: installing VS Code extension {extension}")
        sbx.run_script(name, "set -e\n" + _FIND_SERVER
                       + f'"$server" --install-extension {shlex.quote(extension)} </dev/null\n', timeout=300)
    still = [item for item in missing if item.lower() not in (installed_extensions(name) or set())]
    if still:
        raise lifecycle.LifecycleError(f"VS Code extensions are still missing: {', '.join(still)}")
