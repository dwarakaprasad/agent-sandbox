"""Remote Control is connected, if it was started."""

from . import FAIL, PASS, SKIPPED, Check
from .. import lifecycle, remote, sbx

AREA = "Remote Control"


def checks(profile):
    if "remote_control" not in profile:
        return []
    title, name = "server is connected", lifecycle.name_of(profile)
    if (sbx.inspect(name) or {}).get("state") != "running":
        return [Check(AREA, title, SKIPPED, "the sandbox is not running")]
    try:
        server = remote.read(name)
    except (sbx.SbxError, lifecycle.LifecycleError) as exc:
        return [Check(AREA, title, FAIL, str(exc).splitlines()[-1])]
    if server.state == "stopped":
        return [Check(AREA, title, SKIPPED, "not started; start it with: sbxctl remote start")]
    return [Check(AREA, title, PASS if server.state == "connected" else FAIL, f"{server.state}, {server.mode}")]
