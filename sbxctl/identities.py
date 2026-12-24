"""Identities on this machine: which credentials exist and where their keys are.

The file holds paths to keys, never the keys themselves.
"""

import json
import os
import re
import stat
import tomllib
from pathlib import Path

from .config import SERVICES, ConfigError, config_dir

PROJECT = Path(__file__).resolve().parent.parent

NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")
_NUMBER = re.compile(r"[0-9]+")
_PATH = re.compile(r"/[^\0\n]*")
_GITHUB = {
    "client_id": re.compile(r"[A-Za-z0-9._-]+"),
    "app_id": _NUMBER,
    "installation_id": _NUMBER,
    "bot": re.compile(r"[A-Za-z0-9-]+\[bot\]"),
    "private_key": _PATH,
}
_SERVICE = {"key_file": _PATH}


def file_path():
    return config_dir() / "identities.toml"


def check_private(path):
    """Refuse a file that others can read, or that could be published by accident."""
    path = Path(path)
    try:
        info = path.stat()
    except OSError as exc:
        raise ConfigError(f"{path}: {exc.strerror}") from None
    if not stat.S_ISREG(info.st_mode):
        raise ConfigError(f"{path} is not a file")
    if path.resolve().is_relative_to(PROJECT):
        raise ConfigError(f"{path} is inside the sbxctl project; move it elsewhere")
    if info.st_uid != os.getuid():
        raise ConfigError(f"{path} belongs to another user")
    if info.st_mode & 0o077:
        raise ConfigError(f"{path} can be read by other users; run: chmod 600 '{path}'")


def read_key(path):
    """The single line a service's key file must hold."""
    check_private(path)
    try:
        key = Path(path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        raise ConfigError(f"{path} could not be read") from None
    if not key or len(key.split()) != 1:
        raise ConfigError(f"{path} must hold one key and nothing else")
    return key


def check_profile(profile):
    """Fail early if a profile names an identity that does not exist or is unusable."""
    for service, name in profile.get("identities", {}).items():
        entry = get(service, name)
        check_private(entry["private_key" if service == "github" else "key_file"])


def _check(identities):
    for service, entries in identities.items():
        if service == "anthropic":
            raise ConfigError("anthropic is not supported: Claude Code uses the claude.ai login")
        if service not in SERVICES:
            raise ConfigError(f"unsupported service: {service}")
        if not isinstance(entries, dict):
            raise ConfigError(f"write identities as [{service}.NAME]")
        for name, entry in entries.items():
            where = f"[{service}.{name}]"
            if not NAME.fullmatch(name) or not isinstance(entry, dict):
                raise ConfigError(f"{where} is not a valid identity")
            settings = _GITHUB if service == "github" else _SERVICE
            for key, value in entry.items():
                if key not in settings:
                    raise ConfigError(f"{where} unknown setting: {key}")
                # The value is not repeated: someone may have pasted a key here.
                if not isinstance(value, str) or not settings[key].fullmatch(value):
                    raise ConfigError(f"{where} {key} is not valid")
            if service == "github" and not ("client_id" in entry or "app_id" in entry):
                raise ConfigError(f"{where} needs client_id or app_id")
            for key in ("installation_id", "private_key") if service == "github" else ("key_file",):
                if key not in entry:
                    raise ConfigError(f"{where} needs {key}")


def _parse(text):
    try:
        identities = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"not valid TOML: {exc}") from None
    _check(identities)
    return identities


def load(path=None):
    path = Path(path) if path else file_path()
    if not path.exists():
        return {}
    check_private(path)
    try:
        return _parse(path.read_text(encoding="utf-8"))
    except (ConfigError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from None


def get(service, name, path=None):
    entry = load(path).get(service, {}).get(name)
    if entry is None:
        raise ConfigError(f"no {service} identity named {name}; run: sbxctl identity add {service} {name}")
    return entry


def _save(text, expected):
    """Replace the file in one step, only if it reads back as expected."""
    if _parse(text) != expected:
        raise ConfigError(f"could not update {file_path()} safely; edit it by hand")
    path = file_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _current():
    identities = load()
    return identities, file_path().read_text(encoding="utf-8") if identities else ""


def add(service, name, entry):
    identities, text = _current()
    if name in identities.get(service, {}):
        raise ConfigError(f"{service} identity {name} already exists")
    lines = [f"[{service}.{name}]", *(f"{key} = {json.dumps(value)}" for key, value in entry.items())]
    if text:
        text = text.rstrip("\n") + "\n\n"
    expected = {**identities, service: {**identities.get(service, {}), name: entry}}
    _save(text + "\n".join(lines) + "\n", expected)


def remove(service, name):
    get(service, name)
    identities, text = _current()
    kept, skipping = [], False
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith("["):
            skipping = re.match(rf"\s*\[\s*{service}\s*\.\s*{re.escape(name)}\s*\]", line) is not None
        if not skipping:
            kept.append(line)
    entries = {key: value for key, value in identities[service].items() if key != name}
    expected = {key: value for key, value in identities.items() if key != service}
    if entries:
        expected[service] = entries
    _save("".join(kept), expected)
