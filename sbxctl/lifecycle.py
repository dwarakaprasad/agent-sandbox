"""Create, start, stop and delete the sandbox a profile describes."""

from . import config, sbx
from .log import info

WORKSPACE = "/home/agent/workspace"
SKILLS_MOUNT = "/home/agent/.claude/skills"  # Docker's shared, read-only skills store


class LifecycleError(Exception):
    pass


def name_of(profile):
    name = profile.get("sandbox", {}).get("name")
    if not name:
        raise config.ConfigError("the profile has no [sandbox] name")
    return name


def require(name):
    details = sbx.inspect(name)
    if details is None:
        raise LifecycleError(f"sandbox {name} does not exist; create it first")
    return details


def create(profile):
    name, settings = name_of(profile), profile["sandbox"]
    missing = [key for key in ("kit", "cpus", "memory") if key not in settings]
    if missing:
        raise config.ConfigError(f"[sandbox] is missing: {', '.join(missing)}")
    if name in sbx.names():
        raise LifecycleError(f"sandbox {name} already exists")
    info(f"{name}: creating")
    sbx.create(name, settings["kit"], settings["cpus"], settings["memory"], settings.get("template"))
    # A sandbox stops soon after its last session unless it is started detached.
    sbx.start(name)
    info(f"{name}: running")


def start(name):
    require(name)
    sbx.start(name)
    info(f"{name}: running")


def stop(name):
    require(name)
    sbx.stop(name)
    info(f"{name}: stopped")


def restart(name):
    stop(name)
    start(name)


def unexpected_mounts(details):
    """Host folders in the sandbox, other than Docker's read-only skills store."""
    mounts = [
        mount for mount in details.get("host_mounts") or []
        if not (mount.get("container_target") == SKILLS_MOUNT and mount.get("read_only") is True)
    ]
    return mounts + list(details.get("runtime_mounts") or [])


# Lists work that exists only in the sandbox. The final line proves that the
# whole check ran; without it the caller must assume there may be work.
_UNSAVED_WORK = r"""
set -euo pipefail
export GIT_OPTIONAL_LOCKS=0
workspace=/home/agent/workspace
declare -A seen
check() {
  local dir commits
  dir=$(git -C "$1" rev-parse --show-toplevel)
  [[ -z ${seen[$dir]:-} ]] || return 0
  seen[$dir]=1
  [[ -z $(git -C "$dir" status --porcelain --untracked-files=normal) ]] || echo "$dir: uncommitted changes"
  [[ -z $(git -C "$dir" stash list) ]] || echo "$dir: stashed changes"
  commits=$(git -C "$dir" log --format=%h --branches --not --remotes)
  if git -C "$dir" rev-parse --quiet --verify HEAD >/dev/null; then
    commits+=$(git -C "$dir" log --format=%h HEAD --not --remotes)
  fi
  [[ -z $commits ]] || echo "$dir: commits that were never pushed"
}
repositories=$(find /home/agent -name node_modules -prune -o -name .git -print)
while IFS= read -r entry; do
  [[ -n $entry ]] || continue
  check "$(dirname "$entry")"
  trees=$(git -C "$(dirname "$entry")" worktree list --porcelain)
  while IFS= read -r line; do
    if [[ $line == "worktree "* && -d ${line#worktree } ]]; then check "${line#worktree }"; fi
  done <<< "$trees"
done <<< "$repositories"
if [[ -d $workspace && ! -e $workspace/.git ]]; then
  while IFS= read -r -d '' entry; do
    [[ -d $entry && -n $(find "$entry" -name .git -print -quit) ]] ||
      [[ -z $(find "$entry" ! -type d -print -quit) ]] || echo "$entry: not in a Git repository"
  done < <(find "$workspace" -mindepth 1 -maxdepth 1 -print0)
fi
echo SBXCTL-CHECK-COMPLETE
"""


def unsaved_work(name):
    """Describe work that deleting the sandbox would destroy. Fails if unsure."""
    try:
        lines = sbx.run_script(name, _UNSAVED_WORK).splitlines()
    except sbx.SbxError as exc:
        raise LifecycleError(f"could not check {name} for unpushed work: {exc}") from None
    if not lines or lines[-1] != "SBXCTL-CHECK-COMPLETE":
        raise LifecycleError(f"could not check {name} for unpushed work: the check did not finish")
    return lines[:-1]


def _confirm(name, action):
    try:
        answer = input(f"This will {action} sandbox {name} and everything in it.\nType its name to confirm: ")
    except EOFError:
        answer = ""
    if answer.strip() != name:
        raise LifecycleError("not confirmed; nothing was changed")


def delete(name, discard_work=False, action="delete"):
    details = require(name)
    if unexpected_mounts(details):
        raise LifecycleError(f"{name} has host folders mounted, so sbxctl did not create it; nothing was changed")
    _confirm(name, action)
    if not discard_work:
        was_stopped = details.get("state") == "stopped"
        try:
            work = unsaved_work(name)
        except LifecycleError as exc:
            raise LifecycleError(f"{exc}\nNothing was deleted. Use --discard-work to delete anyway.") from None
        if work:
            if was_stopped:
                sbx.stop(name)
            raise LifecycleError(
                "this work exists only in the sandbox:\n  " + "\n  ".join(work)
                + "\nNothing was deleted. Push it first, or use --discard-work to lose it."
            )
    sbx.remove(name)
    info(f"{name}: deleted")


def recreate(profile, discard_work=False):
    delete(name_of(profile), discard_work, action="delete and recreate")
    create(profile)


def workdir(profile, override=None):
    """The directory to start in, as a full path inside the sandbox."""
    settings = profile.get("workspace", {})
    chosen = override if override is not None else settings.get("workdir")
    if chosen is None:
        repositories = settings.get("repositories", [])
        chosen = repositories[0].split("/")[1] if len(repositories) == 1 else "."
    if not config.is_workdir(chosen):
        raise config.ConfigError("--workdir must be a path inside the workspace, without ..")
    return WORKSPACE if chosen == "." else f"{WORKSPACE}/{chosen}"


def existing_workdir(profile, override=None):
    name, directory = name_of(profile), workdir(profile, override)
    if not sbx.has_directory(name, directory):
        raise LifecycleError(f"{directory} does not exist in {name}; choose another with --workdir")
    return directory


def connect(profile, override=None):
    name = name_of(profile)
    require(name)
    return sbx.shell(name, existing_workdir(profile, override))
