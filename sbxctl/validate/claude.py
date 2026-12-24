"""Claude Code is signed in with claude.ai, answers, and holds no real login."""

from . import FAIL, PASS, PENDING, SKIPPED, Check
from .. import claude, lifecycle, sbx

AREA = "Claude Code"

_TITLES = ("signed in with claude.ai", "login stays outside the sandbox", "answers a prompt")

# A tiny request to the smallest model; nothing is kept in the session history.
_PROMPT = (
    "cd /home/agent && timeout 90 claude -p 'Reply with only the word ready' --model haiku "
    "--no-session-persistence </dev/null"
)


def checks(profile):
    if "claude" not in profile.get("tools", {}):
        return []
    name = lifecycle.name_of(profile)
    if (sbx.inspect(name) or {}).get("state") != "running":
        return [Check(AREA, title, SKIPPED, "the sandbox is not running") for title in _TITLES]
    signed_in, outside, answers = _TITLES
    try:
        method, safe = claude.status(name)
    except (sbx.SbxError, lifecycle.LifecycleError) as exc:
        return [Check(AREA, signed_in, FAIL, str(exc).splitlines()[-1])]
    stays = Check(AREA, outside, PASS if safe else FAIL, "" if safe else "a real token is in Claude's credentials file")
    if method is None:
        return [Check(AREA, signed_in, PENDING, "run: sbxctl login PROFILE"), stays,
                Check(AREA, answers, SKIPPED, "not signed in")]
    if method != "claude.ai":
        return [Check(AREA, signed_in, FAIL, f"uses {method} instead"), stays,
                Check(AREA, answers, SKIPPED, "wrong sign-in")]
    try:
        reply = sbx.run_script(name, _PROMPT, timeout=120).strip()
        answered = Check(AREA, answers, PASS if "ready" in reply.lower() else FAIL)
    except sbx.SbxError as exc:
        answered = Check(AREA, answers, FAIL, str(exc).splitlines()[-1])
    return [Check(AREA, signed_in, PASS), stays, answered]
