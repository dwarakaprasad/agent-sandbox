"""Find out which tools a sandbox has and compare them with a profile."""

import re
from dataclasses import dataclass

PRESENT = "present"
OK, MISSING, MISMATCH = "ok", "missing", "mismatch"

# Tool name -> shell command that prints its version and fails if it is absent.
PROBES = {
    # Java first prints a "Picked up JAVA_TOOL_OPTIONS" line when a proxy is set.
    "java": "java -version 2>&1 | grep -m1 ' version '",
    "node": "node --version",
    "npm": "npm --version",
    "npx": "npx --version",
    "python": "python3 --version",
    "pip": "python3 -m pip --version",
    "uv": "uv --version",
    "go": "go version",
    "gcc": "gcc -dumpfullversion",
    "g++": "g++ -dumpfullversion",
    "make": "make --version",
    "docker": "docker --version",
    "docker-engine": "docker info --format '{{.ServerVersion}}'",
    "docker-compose": "docker compose version",
    "docker-buildx": "docker buildx version",
    "git": "git --version",
    "gh": "gh --version",
    "bash": "bash --version",
    "zsh": "zsh --version",
    "oh-my-zsh": 'test -r "$HOME/.oh-my-zsh/oh-my-zsh.sh" && echo installed',
    "curl": "curl --version",
    "wget": "wget --version",
    "jq": "jq --version",
    "unzip": "unzip -v",
    "tmux": "tmux -V",
    "claude": "claude --version",
}


@dataclass(frozen=True)
class Result:
    tool: str
    required: str
    status: str
    version: str | None


def probe_script(tools):
    lines = []
    if "docker-engine" in tools:
        # The engine may still be starting when the sandbox accepts commands.
        lines.append(
            "if command -v docker >/dev/null; then for _ in $(seq 30); do "
            "docker info >/dev/null 2>&1 && break; sleep 1; done; fi"
        )
    for tool in tools:
        lines.append(
            f"if out=$( {{ {PROBES[tool]}; }} </dev/null 2>&1 ); then "
            f"printf '%s\\tyes\\t%s\\n' '{tool}' \"$(printf %s \"$out\" | tr '\\n\\t' '  ' | cut -c1-200)\"; "
            f"else printf '%s\\tno\\t\\n' '{tool}'; fi"
        )
    return "\n".join(lines) + "\n"


def parse_probe(output, tools):
    """Return {tool: version or None}. Every requested tool must be reported."""
    found = {}
    for line in output.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[0] in tools:
            match = re.search(r"\d+(?:\.\d+)*", parts[2])
            version = match.group() if match else "installed"
            found[parts[0]] = version if parts[1] == "yes" else None
    unreported = [tool for tool in tools if tool not in found]
    if unreported:
        raise ValueError(f"the sandbox gave no result for: {', '.join(unreported)}")
    return found


def satisfies(version, required):
    """A required "21" accepts 21 and 21.0.5, but not 2 or 210.

    A required ">=2.1" accepts 2.1 and anything newer.
    """
    if required == PRESENT:
        return True
    if required.startswith(">="):
        try:
            have, least = ([int(part) for part in v.split(".")] for v in (version, required[2:]))
        except ValueError:
            return False  # installed, but its version is unknown
        size = max(len(have), len(least))
        return have + [0] * (size - len(have)) >= least + [0] * (size - len(least))
    want = required.split(".")
    return version.split(".")[: len(want)] == want


def compare(found, required):
    results = []
    for tool, wanted in required.items():
        version = found[tool]
        if version is None:
            status = MISSING
        else:
            status = OK if satisfies(version, wanted) else MISMATCH
        results.append(Result(tool, wanted, status, version))
    return results
