"""VS Code uses the bot's Git access and has the profile's extensions."""

from . import FAIL, PASS, PENDING, SKIPPED, Check
from .. import lifecycle, sbx
from ..steps import vscode

AREA = "VS Code"

TOKEN_ADVICE = (
    "a personal GitHub token is inside this sandbox, passed on by a VS Code window that is signed in to GitHub. "
    "Close that window, revoke VS Code's access under GitHub > Settings > Applications, recreate the sandbox, "
    "and open it with sbxctl code without signing in"
)

# Counts personal tokens in the memory of VS Code's processes; never prints one.
_TOKEN_SEARCH = r"""
sudo -n python3 -I - <<'EOF'
import glob, os, re
pattern = re.compile(rb"(?:gho_|ghu_|ghp_|github_pat_)[A-Za-z0-9_]{30,}")
processes, tokens = 0, set()
for folder in glob.glob("/proc/[0-9]*"):
    if folder == f"/proc/{os.getpid()}":
        continue
    try:
        with open(folder + "/cmdline", "rb") as file:
            if b".vscode-server" not in file.read():
                continue
        with open(folder + "/maps") as file:
            areas = [line.split() for line in file]
        memory = open(folder + "/mem", "rb", 0)
    except OSError:
        continue  # the process ended
    processes += 1
    with memory:
        for area in areas:
            start, end = (int(part, 16) for part in area[0].split("-"))
            if "r" not in area[1] or area[-1].startswith("[v"):
                continue
            position = start
            while position < end:
                try:
                    memory.seek(position)
                    data = memory.read(min(end - position, 64 << 20))
                except (OSError, ValueError, OverflowError):
                    break
                if not data:
                    break
                for found in pattern.findall(data):
                    token = found[:40]
                    # Skips the sbx placeholder and examples such as ghp_xxxx.
                    if b"sbxproxymanaged" not in token and len(set(token)) >= 15:
                        tokens.add(token)
                position += len(data)
print("SBXCTL", processes, len(tokens))
EOF
"""


def personal_token(name):
    title = "no personal GitHub token"
    try:
        answer = sbx.run_script(name, _TOKEN_SEARCH, timeout=180).split()
        processes, tokens = int(answer[-2]), int(answer[-1])
    except (sbx.SbxError, ValueError, IndexError):
        return Check(AREA, title, FAIL, "the search did not finish")
    if tokens:
        return Check(AREA, title, FAIL, TOKEN_ADVICE)
    if not processes:
        return Check(AREA, title, SKIPPED, "VS Code is not running in the sandbox")
    return Check(AREA, title, PASS)


def checks(profile):
    name = lifecycle.name_of(profile)
    if (sbx.inspect(name) or {}).get("state") != "running":
        return [Check(AREA, title, SKIPPED, "the sandbox is not running") for title in ("settings", "extensions")]
    # Runs even without a [vscode] section, because any VS Code can connect.
    token = personal_token(name)
    if "vscode" not in profile:
        return [token]
    try:
        current = vscode.read_settings(name)
        wrong = [key for key, value in vscode.wanted_settings(profile).items() if current.get(key) != value]
        results = [Check(AREA, "settings", FAIL if wrong else PASS, ", ".join(wrong))]
        installed = vscode.installed_extensions(name)
    except (sbx.SbxError, lifecycle.LifecycleError) as exc:
        return [token, Check(AREA, "settings and extensions", FAIL, str(exc).splitlines()[-1])]
    wanted = profile["vscode"].get("extensions", [])
    if installed is None:
        return [token, *results, Check(AREA, "extensions", PENDING, "installed by: sbxctl code")]
    missing = [item for item in wanted if item.lower() not in installed]
    return [token, *results, Check(AREA, "extensions", FAIL if missing else PASS, ", ".join(missing))]
