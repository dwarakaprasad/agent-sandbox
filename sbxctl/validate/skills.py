"""Shared skills are available and read-only, and hide no project skill."""

import shlex

from . import FAIL, PASS, PENDING, SKIPPED, Check
from .. import lifecycle, sbx

AREA = "Skills"

_LOOK = f"""
cd {lifecycle.SKILLS_MOUNT} 2>/dev/null || {{ echo "no store"; exit; }}
for name in $wanted; do [ -r "$name/SKILL.md" ] || echo "missing $name"; done
if ( : > .sbxctl-check ) 2>/dev/null; then rm -f .sbxctl-check; echo "writable"; fi
for folder in {lifecycle.WORKSPACE}/.claude/skills/*/ {lifecycle.WORKSPACE}/*/.claude/skills/*/; do
  name=$(basename "$folder")
  if [ -r "$folder/SKILL.md" ] && [ -r "$name/SKILL.md" ]; then echo "hidden $name"; fi
done
echo complete
"""


def checks(profile):
    name = lifecycle.name_of(profile)
    wanted = [skill for item in profile.get("skills", []) for skill in item["select"]]
    titles = available, read_only, duplicates = (
        "shared skills are available", "shared skills are read-only", "no skill exists twice")
    if (sbx.inspect(name) or {}).get("state") != "running":
        return [Check(AREA, title, SKIPPED, "the sandbox is not running") for title in titles]
    try:
        lines = sbx.run_script(name, f"wanted={shlex.quote(' '.join(wanted))}\n{_LOOK}", timeout=60).splitlines()
    except sbx.SbxError as exc:
        return [Check(AREA, available, FAIL, str(exc).splitlines()[-1])]
    if lines == ["no store"]:
        status, detail = (FAIL, "the sandbox has no shared skills store") if wanted else (SKIPPED, "none are used")
        return [Check(AREA, available, status, detail)]
    if not lines or lines[-1] != "complete":
        return [Check(AREA, available, FAIL, "the check did not finish")]
    found = {kind: [line.split(" ", 1)[1] for line in lines if line.startswith(kind + " ")]
             for kind in ("missing", "hidden")}
    if not wanted:
        first = Check(AREA, available, SKIPPED, "the profile asks for none")
    elif found["missing"]:
        first = Check(AREA, available, FAIL, "missing: " + ", ".join(found["missing"]))
    else:
        first = Check(AREA, available, PASS, ", ".join(wanted))
    # Claude prefers a shared skill to a project skill of the same name.
    twice = Check(AREA, duplicates, PENDING, "shared skill used instead of the project's: "
                  + ", ".join(sorted(set(found["hidden"])))) if found["hidden"] else Check(AREA, duplicates, PASS)
    return [first, Check(AREA, read_only, FAIL if "writable" in lines else PASS), twice]
