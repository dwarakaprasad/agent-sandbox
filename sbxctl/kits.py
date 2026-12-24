"""Measure kits in throwaway sandboxes and recommend the best match."""

import re
import secrets
from dataclasses import dataclass

from . import capabilities, sbx
from .log import error, info

DEFAULT_CANDIDATES = ["claude", "shell"]

# Each temporary sandbox may use 2 GB of memory, so only a few run at once.
PARALLEL = 3


@dataclass(frozen=True)
class Candidate:
    kit: str
    template: str | None = None

    @property
    def label(self):
        if not self.template:
            return self.kit
        return f"{self.kit} + {self.template.rsplit('/', 1)[-1]}"


def measure(candidate, required):
    """Create a temporary sandbox from the candidate, probe it, and remove it."""
    kit = candidate.label
    label = re.sub(r"[^A-Za-z0-9]+", "-", kit)[-20:].strip("-") or "kit"
    name = f"sbxctl-eval-{label}-{secrets.token_hex(4)}"
    info(f"{kit}: creating temporary sandbox {name}")
    try:
        sbx.create(name, candidate.kit, cpus=2, memory="2g", template=candidate.template)
        info(f"{kit}: checking tools")
        tools = list(required)
        output = sbx.run_script(name, capabilities.probe_script(tools))
        return capabilities.compare(capabilities.parse_probe(output, tools), required)
    finally:
        _clean_up(name)


def _clean_up(name):
    try:
        if name in sbx.names():
            sbx.remove(name)
            info(f"removed {name}")
    except sbx.SbxError as exc:
        error(f"temporary sandbox {name} may still exist; remove it with: sbx rm {name} ({exc})")


def rank(measured):
    """Best kit first: most tools satisfied, then fewest version conflicts."""

    def key(item):
        statuses = [result.status for result in item[1]]
        return (-statuses.count(capabilities.OK), statuses.count(capabilities.MISMATCH), item[0])

    return sorted(measured.items(), key=key)
