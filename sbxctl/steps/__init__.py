"""Bring an existing sandbox in line with its profile. Every step can be rerun."""

from . import credentials, network, shell, tools, workspace

# In the order they run: cloning needs both network access and credentials.
STEPS = {
    "network": network.apply,
    "github": credentials.apply_github,
    "services": credentials.apply_services,
    "workspace": workspace.apply,
    "tools": tools.apply,
    "shell": shell.apply,
}


def run(profile, only=None, approved=()):
    for name, apply in STEPS.items():
        if only in (None, name):
            if apply is tools.apply:
                apply(profile, approved)
            else:
                apply(profile)


def gaps(profile):
    """What a run would change, leaving out tools."""
    return network.gaps(profile) + credentials.gaps(profile) + workspace.gaps(profile) + shell.gaps(profile)
