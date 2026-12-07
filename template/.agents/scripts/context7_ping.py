#!/usr/bin/env python3
"""One request to context7 with the project's key; prints only a status word, never the key.

    python3 .agents/scripts/context7_ping.py

Reads CONTEXT7_API_KEY from the project's `.env` as text (same parser as context7_headers.py), asks
https://context7.com/api/v2/libs/search?libraryName=vite&query=version with `Authorization: Bearer <key>`
and prints one line `CONTEXT7_PING <STATUS>`:
  OK           the server accepts the key (HTTP 200)
  INVALID_KEY  HTTP 401 or 403: revoked or wrong key, only the human can replace it (context7.com/dashboard)
  NO_KEY       no CONTEXT7_API_KEY in `.env`
  REDIRECT     the server answered with a 3xx; it is not followed (see below), so the key is not re-sent
  TLS          this Python cannot verify the server certificate (macOS python.org build without CA certificates):
               says nothing about the key; run `Install Certificates.command` of that Python or use another one
  NETWORK      no answer (offline, DNS, timeout): says nothing about the key
  HTTP_<code>  any other answer (429 is a rate limit, not a bad key)
Exit 0 only for OK. The MCP server keeps the header it built when it connected, so OK here and
`Invalid API key` from the MCP tools together mean: reconnect the server (/mcp) or start a new session.
The key goes only to context7.com, the host the MCP server uses; the URL is not configurable and redirects
are refused: urllib would repeat the Authorization header on the new address.
"""
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from context7_headers import read_key  # noqa: E402  (same .env parser, one source of truth)

URL = "https://context7.com/api/v2/libs/search?libraryName=vite&query=version"


def classify(status):
    """HTTP status (int) or None for 'no answer' -> status word."""
    if status == "TLS":
        return "TLS"
    if status is None:
        return "NETWORK"
    if 300 <= status < 400:
        return "REDIRECT"
    if status == 200:
        return "OK"
    if status in (401, 403):
        return "INVALID_KEY"
    return "HTTP_%d" % status


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a 3xx: urllib would send the Authorization header to the new address too."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # the 3xx then surfaces as an HTTPError with its code


OPEN = urllib.request.build_opener(NoRedirect()).open


def fetch_status(key, urlopen=OPEN, url=URL):
    request = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
    try:
        with urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as e:
        return e.code
    except urllib.error.URLError as e:
        return "TLS" if isinstance(e.reason, ssl.SSLCertVerificationError) else None
    except Exception:  # timeout and the rest: nothing here may carry the key into the output
        return None


def main(urlopen=OPEN):
    key = read_key(Path.cwd() / ".env")
    word = "NO_KEY" if not key else classify(fetch_status(key, urlopen))
    print("CONTEXT7_PING " + word)
    return 0 if word == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
