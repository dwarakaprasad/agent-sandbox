"""Bring an existing sandbox in line with its profile. Every step can be rerun."""

from . import credentials, network, shell, skills, tools, vscode, workspace

# In the order they run: cloning needs both network access and credentials.
STEPS = {
    "network": network.apply,
    "github": credentials.apply_github,
    "services": credentials.apply_services,
    "workspace": workspace.apply,
    "tools": tools.apply,
    "shell": shell.apply,
    "vscode": vscode.apply,
    "skills": skills.apply,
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
    return [gap for step in (network, credentials, workspace, shell, vscode, skills) for gap in step.gaps(profile)]
