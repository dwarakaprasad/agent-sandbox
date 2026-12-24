"""Load, merge and check profiles."""

import os
import re
import tomllib
from pathlib import Path, PurePosixPath

from .capabilities import PRESENT, PROBES

SHIPPED_PROFILES = Path(__file__).resolve().parent.parent / "profiles"

# Services whose key sbx keeps out of the sandbox with the claude kit. It never
# injected keys for groq, mistral, nebius and xai when tested with sbx 0.57.0.
SERVICES = {"github", "openai", "google", "openrouter"}
SPAWN_MODES = {"same-dir", "worktree", "session"}

_SANDBOX_NAME = re.compile(r"(?=.{2,63}\Z)[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)*")
_PROFILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_REPOSITORY = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/(?!\.{1,2}\Z)[A-Za-z0-9._][A-Za-z0-9._-]*")
SKILL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_HOST = re.compile(r"[A-Za-z0-9*\[][A-Za-z0-9*.:/\[\]-]*")
_SIMPLE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_MEMORY = re.compile(r"[1-9][0-9]*[mg]")
_VERSION = re.compile(r"(>=)?[0-9]+(\.[0-9]+)*")


class ConfigError(Exception):
    pass


def config_dir():
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "sbxctl"


def _strings(value):
    return isinstance(value, list) and all(isinstance(item, str) and item for item in value)


def _hosts(value):
    return _strings(value) and all(_HOST.fullmatch(item) for item in value)


def _whole_number(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _matches(pattern):
    return lambda value: isinstance(value, str) and pattern.fullmatch(value) is not None


def is_workdir(value):
    if not isinstance(value, str) or not value or "\0" in value:
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and ".." not in path.parts


# Section -> setting -> (check, what a valid value looks like)
_SCHEMA = {
    "sandbox": {
        "name": (_matches(_SANDBOX_NAME), "2-63 letters, numbers, hyphens or periods"),
        "kit": (lambda v: isinstance(v, str) and v != "" and not v.startswith("-"), "a kit name or reference"),
        "template": (lambda v: isinstance(v, str) and not v.startswith("-"), "an image, or empty for the kit's own"),
        "cpus": (lambda v: _whole_number(v) and v >= 1, "a whole number of 1 or more"),
        "memory": (_matches(_MEMORY), 'a size such as "8g" or "512m"'),
    },
    "workspace": {
        "repositories": (
            lambda v: _strings(v) and all(_REPOSITORY.fullmatch(item) for item in v)
            and len({item.split("/")[1].lower() for item in v}) == len(v),
            'a list of "OWNER/REPOSITORY" names, each with a different REPOSITORY',
        ),
        "workdir": (is_workdir, "a path inside the workspace, without .."),
    },
    "shell": {
        "theme": (_matches(re.compile(r"[A-Za-z0-9._/-]+")), "an Oh My Zsh theme name"),
        "plugins": (
            lambda v: _strings(v) and all(re.fullmatch(r"[A-Za-z0-9._-]+", item) for item in v),
            "a list of Oh My Zsh plugin names",
        ),
    },
    "network": {
        "allow": (_hosts, "a list of host names"),
        "deny": (_hosts, "a list of host names"),
    },
    "vscode": {
        "extensions": (
            lambda v: _strings(v) and all(re.fullmatch(r"[\w-]+\.[\w.-]+", item) for item in v),
            'a list of extension IDs such as "publisher.name"',
        ),
    },
    "remote_control": {
        "spawn": (lambda v: isinstance(v, str) and v in SPAWN_MODES, "one of: " + ", ".join(sorted(SPAWN_MODES))),
        "capacity": (lambda v: _whole_number(v) and v >= 1, "a whole number of 1 or more"),
    },
}


def _check_section(name, table):
    if name == "tools":
        for tool, version in table.items():
            if tool not in PROBES:
                raise ConfigError(f"[tools] unknown tool: {tool}")
            if version != PRESENT and not _matches(_VERSION)(version):
                raise ConfigError(f'[tools] {tool} must be "present", a version such as "21" or a minimum such as ">=2.1"')
        return
    if name == "identities":
        for service, identity in table.items():
            if service == "anthropic":
                raise ConfigError("[identities] anthropic is not supported: Claude Code uses the claude.ai login")
            if service not in SERVICES:
                raise ConfigError(f"[identities] unsupported service: {service}")
            if not _matches(_SIMPLE_NAME)(identity):
                raise ConfigError(f"[identities] {service} must be the name of an identity")
        return
    if name not in _SCHEMA:
        raise ConfigError(f"unknown section: [{name}]")
    for setting, value in table.items():
        if setting not in _SCHEMA[name]:
            raise ConfigError(f"[{name}] unknown setting: {setting}")
        valid, expected = _SCHEMA[name][setting]
        if not valid(value):
            raise ConfigError(f"[{name}] {setting} must be {expected}")


def _check(profile):
    for name, value in profile.items():
        if name == "skills":
            if not isinstance(value, list):
                raise ConfigError("skills must be written as [[skills]]")
            for skill in value:
                if not isinstance(skill, dict) or set(skill) - {"repo", "select"}:
                    raise ConfigError("[[skills]] accepts only repo and select")
                if not _matches(_REPOSITORY)(skill.get("repo")):
                    raise ConfigError('[[skills]] repo must be "OWNER/REPOSITORY"')
                names = skill.get("select")
                if not (_strings(names) and names and all(SKILL.fullmatch(item) for item in names)):
                    raise ConfigError("[[skills]] select must be a list of skill names")
        elif not isinstance(value, dict):
            raise ConfigError(f"unknown setting: {name}")
        else:
            _check_section(name, value)


def _find(name):
    if not isinstance(name, str) or not _PROFILE_NAME.fullmatch(name):
        raise ConfigError(f"invalid profile name: {name}")
    for folder in (config_dir() / "profiles", SHIPPED_PROFILES):
        path = folder / f"{name}.toml"
        if path.is_file():
            return path
    raise ConfigError(f"profile {name} not found; expected {config_dir() / 'profiles' / (name + '.toml')}")


def user_profiles():
    return sorted(path.stem for path in (config_dir() / "profiles").glob("*.toml"))


def _merge(base, override):
    """Settings in override win. Tables are merged; lists are replaced."""
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load(name, _seen=()):
    """Return the checked profile, including everything it extends."""
    if name in _seen:
        raise ConfigError("profiles extend each other in a loop: " + " -> ".join((*_seen, name)))
    path = _find(name)
    try:
        profile = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError, OSError) as exc:
        raise ConfigError(f"{path}: {exc}") from None
    parent = profile.pop("extends", None)
    try:
        _check(profile)
    except ConfigError as exc:
        raise ConfigError(f"{path}: {exc}") from None
    if parent is not None:
        profile = _merge(load(parent, (*_seen, name)), profile)
    network = profile.get("network", {})
    both = set(network.get("allow", [])) & set(network.get("deny", []))
    if both:
        raise ConfigError(f"{path}: [network] both allows and denies {', '.join(sorted(both))}")
    return profile
