"""Terminal messages with credentials removed."""

import re
import sys

_SECRETS = [
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S),
    re.compile(r"\bgithub_pat_\w+"),
    re.compile(r"\bgh[opsur]_[\w.\-]+"),
    re.compile(r"\beyJ[\w\-]+\.[\w\-]+(?:\.[\w\-]+)?"),
    re.compile(r"\bsk-[\w\-]{8,}"),
]


def redact(text):
    for pattern in _SECRETS:
        text = pattern.sub("[REDACTED]", text)
    return text


def info(message):
    print(redact(message), file=sys.stderr, flush=True)


def error(message):
    info(f"error: {message}")
