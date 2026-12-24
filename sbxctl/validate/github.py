"""GitHub works as the bot, and no real credential is inside the sandbox."""

import re
import shlex

from . import FAIL, PASS, SKIPPED, Check
from .. import identities, lifecycle, sbx

# GitHub App keys use these headers; SSH host keys, which are normal, do not. The
# header must be followed by key data, so that examples in documentation don't count.
_LEAKS = r"""
pattern='ghs_[A-Za-z0-9_.-]{20}|github_pat_[A-Za-z0-9_]{20}|sk-ant-[a-z]+[0-9]{2}-(?!proxy-managed)[A-Za-z0-9_-]{20}|BEGIN (RSA )?PRIVATE KEY-----(\s|\\n)*[A-Za-z0-9+/]{40}'
{ grep -zrIlsP --exclude-dir=workspace --exclude-dir=node_modules -e "$pattern" /home/agent /etc /run /tmp /var/tmp || true
  for file in /proc/[0-9]*/environ; do
    if grep -zqP -e "$pattern" "$file"; then echo "$file"; fi
  done
} 2>/dev/null
echo complete
"""

_AGENT = r"""
if [[ -z ${SSH_AUTH_SOCK:-} ]]; then echo absent; exit; fi
timeout 10 ssh-add -l >/dev/null 2>&1; [[ $? -ge 2 ]] && echo absent || echo reachable
"""


def _attempt(area, title, action):
    """Run one check. Anything unexpected is a failure, never a pass."""
    try:
        status, detail = action()
    except sbx.SbxError as exc:
        status, detail = FAIL, str(exc).splitlines()[-1]
    return Check(area, title, status, detail)


def _repository(name, repository):
    url = shlex.quote(f"https://github.com/{repository}.git")
    sbx.run_script(name, f"GIT_TERMINAL_PROMPT=0 timeout 60 git ls-remote --quiet {url} HEAD", timeout=90)
    return PASS, ""


def _bot(name, bot):
    found = sbx.run_script(name, "git config user.name; git config user.email", timeout=60).splitlines()
    if len(found) == 2 and bot and found[0] == bot and re.fullmatch(
            rf"\d+\+{re.escape(bot)}@users\.noreply\.github\.com", found[1]):
        return PASS, bot
    return FAIL, "Git is not set up to commit as the bot; run: sbxctl provision PROFILE --only github"


def _leaks(name):
    lines = sbx.run_script(name, _LEAKS, timeout=300).splitlines()
    if not lines or lines[-1] != "complete":
        return FAIL, "the search did not finish"
    return (FAIL, ", ".join(lines[:-1])) if lines[:-1] else (PASS, "")


def _agent(name):
    found = sbx.run_script(name, _AGENT, timeout=60).strip()
    return (PASS, "") if found == "absent" else (FAIL, "an SSH agent answers inside the sandbox")


def _blocked(name, host):
    answer = sbx.run_script(name, f"curl -s --max-time 20 {shlex.quote('https://' + host)} || true", timeout=60)
    return (PASS, "") if answer.startswith("Blocked by") else (FAIL, "the connection was not blocked")


def _no_global_secret():
    if "github" in sbx.secrets():
        return FAIL, "sandboxes may use this personal credential; remove it with: sbx secret rm github"
    return PASS, ""


def checks(profile):
    name = lifecycle.name_of(profile)
    identity = profile.get("identities", {}).get("github")
    jobs = []
    if identity:
        bot = identities.get("github", identity).get("bot")
        jobs.append(("GitHub", "commits use the bot", lambda: _bot(name, bot)))
    for repository in profile.get("workspace", {}).get("repositories", []):
        jobs.append(("GitHub", f"can read {repository}", lambda repo=repository: _repository(name, repo)))
    jobs += [
        ("Isolation", "no key or real token inside", lambda: _leaks(name)),
        ("Isolation", "no SSH agent inside", lambda: _agent(name)),
    ]
    denied = [host for host in profile.get("network", {}).get("deny", []) if re.fullmatch(r"[A-Za-z0-9.-]+(:[0-9]+)?", host)]
    for host in denied:
        jobs.append(("Isolation", f"{host} is blocked", lambda host=host: _blocked(name, host)))

    if (sbx.inspect(name) or {}).get("state") == "running":
        results = [_attempt(*job) for job in jobs]
    else:
        results = [Check(area, title, SKIPPED, "the sandbox is not running") for area, title, _ in jobs]
    if not denied:
        results.append(Check("Isolation", "a denied host is blocked", SKIPPED, "the profile denies no single host"))
    results.append(_attempt("Isolation", "no personal GitHub secret for all sandboxes", _no_global_secret))
    for title in ("pull request permissions", "branch protection"):
        results.append(Check("GitHub", title, SKIPPED, "owned by you, in the App and repository settings"))
    return results
