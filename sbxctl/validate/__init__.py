"""Run the checks for a sandbox and report what actually happened."""

import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from ..log import redact

PASS, FAIL, SKIPPED, PENDING = "PASS", "FAIL", "SKIPPED", "PENDING"


@dataclass(frozen=True)
class Check:
    area: str
    name: str
    status: str
    detail: str = ""


def run(profile):
    from . import access, claude, github, remote, sandbox, skills, tools, vscode

    return [check for area in (sandbox, access, github, tools, claude, vscode, skills, remote) for check in area.checks(profile)]


def write_report(name, checks):
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    folder = Path(base) / "sbxctl" / "reports"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = folder / f"{name}.json"
    report = {
        "sandbox": name,
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "checks": [asdict(check) for check in checks],
    }
    path.write_text(redact(json.dumps(report, indent=2)) + "\n", encoding="utf-8")
    return path
