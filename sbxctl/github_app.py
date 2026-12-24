"""Sign in to GitHub as an App and create short-lived installation tokens."""

import base64
import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

from . import identities
from .log import redact

API = "https://api.github.com"


class GitHubError(Exception):
    pass


def _encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=")


def app_jwt(entry):
    """A signed statement, valid for nine minutes, that proves we hold the App's key."""
    identities.check_private(entry["private_key"])
    now = int(time.time())
    claims = {"iat": now - 60, "exp": now + 540, "iss": entry.get("client_id") or entry["app_id"]}
    body = b".".join(_encode(json.dumps(part).encode()) for part in ({"alg": "RS256", "typ": "JWT"}, claims))
    try:
        signed = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", entry["private_key"], "-passin", "pass:"],
            input=body, capture_output=True, timeout=20,
        )
    except FileNotFoundError:
        raise GitHubError("openssl is not installed") from None
    except subprocess.TimeoutExpired:
        raise GitHubError("openssl did not finish") from None
    if signed.returncode != 0:
        raise GitHubError(f"{entry['private_key']} is not a usable private key")
    return (body + b"." + _encode(signed.stdout)).decode()


def call(path, token, method="GET"):
    request = urllib.request.Request(API + path, method=method, headers={
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "sbxctl",
        "X-GitHub-Api-Version": "2022-11-28",
    })
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.load(exc).get("message", "")
        except (ValueError, AttributeError):
            detail = ""
        raise GitHubError(redact(f"GitHub answered {exc.code} for {path}: {detail}")) from None
    except (OSError, ValueError) as exc:
        raise GitHubError(redact(f"could not reach GitHub: {exc}")) from None


def installations(jwt):
    found, page = [], 1
    while True:
        batch = call(f"/app/installations?per_page=100&page={page}", jwt)
        found += batch
        if len(batch) < 100:
            return found
        page += 1


def bot_name(jwt):
    return call("/app", jwt)["slug"] + "[bot]"


def installation_token(entry):
    path = f"/app/installations/{entry['installation_id']}/access_tokens"
    return call(path, app_jwt(entry), method="POST")["token"]


def commit_identity(entry, token):
    """The name and email that make GitHub show commits as the bot's."""
    bot = entry.get("bot") or bot_name(app_jwt(entry))
    user = call("/users/" + urllib.parse.quote(bot), token)
    return bot, f"{user['id']}+{bot}@users.noreply.github.com"
