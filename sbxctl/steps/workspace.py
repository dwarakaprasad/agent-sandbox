"""Clone the profile's repositories. Existing clones are left as they are."""

import shlex

from .. import lifecycle, sbx
from ..log import info

_CLONE = """
set -euo pipefail
export GIT_TERMINAL_PROMPT=0
cd {workspace}
if [[ -e {folder}/.git ]]; then
  # The setting itself, before any URL rewriting.
  origin=$(git -C {folder} config --get remote.origin.url || true)
  origin=${{origin%/}}; origin=${{origin%.git}}
  if [[ ${{origin,,}} =~ github\\.com[:/]{pattern}$ ]]; then echo present; else echo different; fi
elif [[ -e {folder} && -n $(ls -A {folder}) ]]; then
  echo occupied
else
  git clone --quiet {url} {folder}
  echo cloned
fi
"""


def gaps(profile):
    name = lifecycle.name_of(profile)
    return [f"clone {repository}" for repository in profile.get("workspace", {}).get("repositories", [])
            if not sbx.has_directory(name, f"{lifecycle.WORKSPACE}/{repository.split('/')[1]}/.git")]


def apply(profile):
    name = lifecycle.name_of(profile)
    for repository in profile.get("workspace", {}).get("repositories", []):
        folder = repository.split("/")[1]
        script = _CLONE.format(
            workspace=lifecycle.WORKSPACE, folder=shlex.quote(folder),
            url=shlex.quote(f"https://github.com/{repository}.git"),
            pattern=repository.lower().replace(".", "\\."),
        )
        result = sbx.run_script(name, script, timeout=900).strip()
        if result == "different":
            raise lifecycle.LifecycleError(f"{folder} in {name} is a clone of another repository; it was left alone")
        if result == "occupied":
            raise lifecycle.LifecycleError(f"{folder} in {name} exists but is not a Git repository; it was left alone")
        if result not in ("present", "cloned"):
            raise lifecycle.LifecycleError(f"cloning {repository} into {name} did not finish")
        info(f"{name}: {repository} {'already cloned' if result == 'present' else 'cloned'}")
