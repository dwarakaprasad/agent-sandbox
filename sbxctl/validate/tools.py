"""Every tool in the profile is present, at a version it accepts."""

from . import FAIL, PASS, SKIPPED, Check
from .. import capabilities, lifecycle, sbx
from ..steps import tools

AREA = "Tools"


def checks(profile):
    name, required = lifecycle.name_of(profile), profile.get("tools", {})
    if (sbx.inspect(name) or {}).get("state") != "running":
        return [Check(AREA, tool, SKIPPED, "the sandbox is not running") for tool in required]
    try:
        results = tools.find(name, required)
    except (sbx.SbxError, ValueError) as exc:
        return [Check(AREA, "tools could be examined", FAIL, str(exc))]
    return [
        Check(AREA, r.tool, PASS, r.version) if r.status == capabilities.OK
        else Check(AREA, r.tool, FAIL, f"has {r.version or 'none'}, needs {r.required}")
        for r in results
    ]
