"""Add the profile's shared skills to Docker's store.

The store belongs to the user and serves every sandbox, so a skill that is
already there is never replaced, whatever repository it came from.
"""

from .. import lifecycle, sbx
from ..log import info


def _missing(profile):
    present = set(sbx.skills()) if profile.get("skills") else set()
    return [(item["repo"], names) for item in profile.get("skills", [])
            if (names := [name for name in item["select"] if name not in present])]


def gaps(profile):
    return [f"add shared skill {name} from {repo}" for repo, names in _missing(profile) for name in names]


def add(repo, names):
    sbx.add_skills(repo, names)
    absent = set(names) - set(sbx.skills())
    if absent:
        raise lifecycle.LifecycleError(f"skills were not added: {', '.join(sorted(absent))}")
    info(f"added for every sandbox: {', '.join(names)} (from {repo})")


def apply(profile):
    missing = _missing(profile)
    for repo, names in missing:
        add(repo, names)
    if profile.get("skills") and not missing:
        info(f"{lifecycle.name_of(profile)}: shared skills are already in the store")
