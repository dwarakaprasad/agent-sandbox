"""Connect a sandbox to its identities. The sandbox only ever sees placeholders."""

import shlex

from .. import config, github_app, identities, lifecycle, sbx, token_helper
from ..log import info

REFRESH = "45m"  # GitHub tokens last one hour

# Git then uses HTTPS, where sbx can add the token, whatever URL a project uses.
_GIT_SETUP = """
set -e
git config --global user.name {name}
git config --global user.email {email}
key=url.https://github.com/.insteadOf
git config --global --unset-all "$key" || true
git config --global --add "$key" git@github.com:
git config --global --add "$key" ssh://git@github.com/
"""

_GIT_RESET = """
for key in user.name user.email url.https://github.com/.insteadOf; do
  git config --global --unset-all "$key" || true
done
"""


def gaps(profile):
    name = lifecycle.name_of(profile)
    wanted, stored = set(profile.get("identities", {})), sbx.secrets(name) & config.SERVICES
    return ([f"connect {service}" for service in sorted(wanted - stored)]
            + [f"disconnect {service}" for service in sorted(stored - wanted)])


def _apply(name, service, identity):
    if identity:
        identities.get(service, identity)
        sbx.set_secret(name, service, token_helper.command(service, identity), REFRESH)
        info(f"{name}: {service} uses identity {identity}")
    elif service in sbx.secrets(name):
        sbx.remove_secret(name, service)
        info(f"{name}: {service} credential removed")
        return True
    return False


def apply_github(profile):
    name = lifecycle.name_of(profile)
    identity = profile.get("identities", {}).get("github")
    if not identity:
        if _apply(name, "github", None):
            sbx.run_script(name, _GIT_RESET, timeout=60)
        return
    entry = identities.get("github", identity)
    bot, email = github_app.commit_identity(entry, github_app.installation_token(entry))
    _apply(name, "github", identity)
    sbx.run_script(name, _GIT_SETUP.format(name=shlex.quote(bot), email=shlex.quote(email)), timeout=60)
    info(f"{name}: commits are made as {bot}")


def apply_services(profile):
    name = lifecycle.name_of(profile)
    for service in sorted(config.SERVICES - {"github"}):
        _apply(name, service, profile.get("identities", {}).get(service))
