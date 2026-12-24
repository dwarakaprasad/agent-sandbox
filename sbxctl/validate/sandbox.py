"""The sandbox runs, is isolated from host folders, and has a usable workspace."""

from . import FAIL, PASS, SKIPPED, Check
from .. import lifecycle, sbx

AREA = "Sandbox"

_WRITE_TEST = f"""
set -e
file=$(mktemp {lifecycle.WORKSPACE}/.sbxctl-check.XXXXXX)
trap 'rm -f "$file"' EXIT
echo written > "$file"
[ "$(cat "$file")" = written ]
echo usable
"""


def checks(profile):
    name = lifecycle.name_of(profile)
    details = lifecycle.require(name)

    mounts = lifecycle.unexpected_mounts(details)
    paths = ", ".join(str(mount.get("host_path", mount)) for mount in mounts)
    results = [Check(AREA, "no host folder is mounted", FAIL if mounts else PASS, paths)]

    if details.get("state") != "running":
        results.insert(0, Check(AREA, "is running", FAIL, f"state: {details.get('state')}"))
        results.append(Check(AREA, "workspace is writable", SKIPPED, "the sandbox is not running"))
        return results
    results.insert(0, Check(AREA, "is running", PASS))
    try:
        usable = sbx.run_script(name, _WRITE_TEST, timeout=60).strip() == "usable"
        results.append(Check(AREA, "workspace is writable", PASS if usable else FAIL))
    except sbx.SbxError as exc:
        results.append(Check(AREA, "workspace is writable", FAIL, str(exc)))
    return results
