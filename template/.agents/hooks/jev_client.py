"""
Tiny stdlib client for the Jev decisions API on OpenRouter.

Shared by the judge hook (hooks/pre_tool_use_judge.py) and the PR triage skill
(skills/piv-triage-pr/scripts/classify.py). No third-party dependencies.

API docs: https://openrouter.ai/docs/guides/community/jev
Key lookup order: $OPENROUTER_API_KEY, then a `.env` file in the project root
(found by walking up from the working directory) as `OPENROUTER_API_KEY=...`. That file is
gitignored and blocked from the agent by pre_tool_use_secrets.py.
Set JEV_BACKEND=off to disable every call (hooks then do nothing).

Everything sent to the provider goes through redact() first. Redaction is best
effort, not a guarantee: do not enable the judge on projects whose command lines
or file contents must never leave the machine.
"""

import json
import os
import re
import ssl
import urllib.error
import urllib.request
from pathlib import Path

ENDPOINT = "https://openrouter.ai/api/alpha/decisions"
# Test hook only: a loopback override, so the key can never be redirected off-machine.
_override = os.environ.get("JEV_ENDPOINT", "")
if _override.startswith(("http://127.0.0.1", "http://localhost")):
    ENDPOINT = _override
MODEL = os.environ.get("JEV_MODEL", "typesafe/jev-1.13")
KEY_FILENAME = ".env"
KEY_VAR = "OPENROUTER_API_KEY"


class JevUnavailable(Exception):
    """No key, disabled, network/HTTP error or malformed reply. Callers fail open."""


def _read_dotenv_value(path, name):
    """Value of `name` in a .env file (KEY=VALUE, optional `export`, quotes, # comments)."""
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            value = value.strip()
            if value[:1] in "\"'":
                end = value.find(value[0], 1)
                value = value[1:end] if end != -1 else value[1:]
            else:
                value = value.split(" #", 1)[0].strip()
            return value or None
    return None


def load_key(start=None):
    if os.environ.get("JEV_BACKEND", "").lower() in ("off", "0", "false"):
        return None
    key = os.environ.get(KEY_VAR, "").strip()
    if key:
        return key
    here = Path(start or os.getcwd()).resolve()
    for folder in (here, *here.parents):
        value = _read_dotenv_value(folder / KEY_FILENAME, KEY_VAR)
        if value:
            return value
    return None


_REDACTIONS = (
    (re.compile(r"sk-[A-Za-z0-9_\-]{16,}"), "[REDACTED_KEY]"),
    (re.compile(r"\b(ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{16,}"), "[REDACTED_TOKEN]"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "[REDACTED_AWS]"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9\-]{10,}"), "[REDACTED_SLACK]"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{16,}"), r"\1[REDACTED]"),
    (re.compile(r"(?i)((?:api[_-]?key|token|secret|password|passwd|authorization)\s*[=:]\s*)[\"']?[^\s\"']{6,}"), r"\1[REDACTED]"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|$)", re.S), "[REDACTED_PRIVATE_KEY]"),
    (re.compile(r"://([^/\s:@]+):([^/\s@]+)@"), r"://\1:[REDACTED]@"),
)


def redact(text: str) -> str:
    for pattern, repl in _REDACTIONS:
        text = pattern.sub(repl, text)
    return text


def clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + f"... [+{len(text) - limit} chars]"


def noul(instructions: str, true: str, false: str) -> dict:
    return {"type": "noul", "instructions": instructions, "criteria": {"true": true, "false": false}}


def choice(instructions: str, options: dict) -> dict:
    return {"type": "choice", "instructions": instructions, "criteria": options}


def score(instructions: str, levels: list) -> dict:
    return {"type": "score", "instructions": instructions, "criteria": levels}


def _ssl_context():
    """Some Python builds (e.g. python.org macOS installs) ship without CA roots, which
    makes every HTTPS call fail verification and the hooks fail open silently. Fall back
    to the OS bundle when the default store is empty. Verification stays ON."""
    context = ssl.create_default_context()
    if not context.get_ca_certs():
        for bundle in (os.environ.get("SSL_CERT_FILE", ""), "/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt"):
            if bundle and os.path.exists(bundle):
                return ssl.create_default_context(cafile=bundle)
    return context


def decide(state, questions: dict, timeout: float = 4.0, start=None) -> dict:
    """POST one decisions request. Returns {"answers": ..., "usage": ...}.

    Raises JevUnavailable on every failure so callers have a single thing to catch.
    """
    key = load_key(start)
    if not key:
        raise JevUnavailable("no key")
    body = json.dumps({"model": MODEL, "state": state, "questions": questions}).encode("utf-8")
    request = urllib.request.Request(
        ENDPOINT,
        data=body,
        method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout, context=_ssl_context()) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise JevUnavailable(f"http {error.code}") from error
    except Exception as error:  # noqa: BLE001 - timeout, DNS, TLS, bad JSON
        raise JevUnavailable(type(error).__name__) from error
    if not isinstance(data, dict) or not isinstance(data.get("answers"), dict):
        raise JevUnavailable("malformed response")
    return {"answers": data["answers"], "usage": data.get("usage", {})}
