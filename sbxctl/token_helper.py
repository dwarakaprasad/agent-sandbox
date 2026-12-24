"""Print one credential for the sbx daemon.

Run through bin/sbxctl-token, on the host, whenever sbx needs a fresh value.
"""

import argparse
import shlex
import sys
from pathlib import Path

from . import github_app, identities
from .config import ConfigError
from .log import error

PROGRAM = Path(__file__).resolve().parent.parent / "bin" / "sbxctl-token"


def command(service, name):
    """The shell command that sbx stores and runs for one identity."""
    return shlex.join([sys.executable, str(PROGRAM), "--identities", str(identities.file_path()), service, name])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="sbxctl-token", description="Print a credential for the sbx daemon.")
    parser.add_argument("--identities", required=True, metavar="FILE")
    parser.add_argument("service", metavar="SERVICE")
    parser.add_argument("name", metavar="NAME")
    args = parser.parse_args(argv)
    if sys.stdout.isatty():
        error("refusing to print a credential to a terminal")
        return 1
    try:
        entry = identities.get(args.service, args.name, args.identities)
        if args.service == "github":
            value = github_app.installation_token(entry)
        else:
            value = identities.read_key(entry["key_file"])
    except (ConfigError, github_app.GitHubError) as exc:
        error(str(exc))
        return 1
    print(value)
    return 0
