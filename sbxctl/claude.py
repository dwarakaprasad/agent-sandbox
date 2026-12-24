"""Claude Code's sign-in.

sbx keeps the claude.ai login on the host and shares it with every sandbox. The
credentials file inside a sandbox holds only placeholders.
"""

import json

from . import lifecycle, sbx
from .log import info

PLACEHOLDER = "proxy-managed"

_STATUS = r"""
claude auth status </dev/null 2>/dev/null || true
echo SBXCTL-FILE
file=${CLAUDE_CONFIG_DIR:-$HOME/.claude}/.credentials.json
[ ! -e "$file" ] || cat "$file"
"""


def _tokens(value):
    """Every token in the credentials file, wherever it is nested."""
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, str) and "token" in key.lower():
                yield item
            else:
                yield from _tokens(item)
    elif isinstance(value, list):
        for item in value:
            yield from _tokens(item)


def status(name):
    """(method or None, whether every stored token is a placeholder)."""
    answer, _, file = sbx.run_script(name, _STATUS, timeout=60).partition("SBXCTL-FILE")
    try:
        details = json.loads(answer)
        stored = json.loads(file) if file.strip() else {}
    except ValueError:
        raise lifecycle.LifecycleError(f"could not read Claude Code's sign-in in {name}") from None
    method = details.get("authMethod") if details.get("loggedIn") else None
    return method, all(PLACEHOLDER in token for token in _tokens(stored))


def login(profile):
    name = lifecycle.name_of(profile)
    if lifecycle.require(name).get("state") != "running":
        lifecycle.start(name)
    method, safe = status(name)
    if method is None:
        info("Open the link in your browser to sign in with claude.ai, and paste the code here if asked.")
        sbx.interactive(name, ["claude", "auth", "login"])
        method, safe = status(name)
        if method is None:
            raise lifecycle.LifecycleError("Claude Code is still not signed in")
    if not safe:
        raise lifecycle.LifecycleError(
            f"a real Claude login is stored inside {name}; sign out there with: claude auth logout")
    if method != "claude.ai":
        raise lifecycle.LifecycleError(f"Claude Code uses {method}, but sbxctl supports only a claude.ai login")
    info(f"{name}: Claude Code is signed in with claude.ai; the login itself stays on this machine")
