#!/usr/bin/env python3
"""Print the Authorization header for an MCP server from a key in the project's .env.

Usage (as `headersHelper` of a server in .mcp.json): python3 .agents/scripts/mcp_headers.py NAME
NAME is the variable in .env (for example YT_AI_KB_API_KEY). The key never goes into .mcp.json.
Prints {"Authorization": "Bearer <key>"}; with no key prints {} and says so on stderr.
"""
import json, re, sys
from pathlib import Path


def read_key(env_file, name):
    line = re.compile(r"^\s*(?:export\s+)?" + re.escape(name) + r"\s*=\s*(.*?)\s*$")
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    key = ""
    for text in lines:
        m = line.match(text)
        if m:
            value = m.group(1)
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            key = value.strip()  # the last assignment wins, as in a shell
    return key


def main(argv):
    if len(argv) != 1 or not re.fullmatch(r"[A-Z][A-Z0-9_]*", argv[0]):
        print("usage: mcp_headers.py NAME", file=sys.stderr)
        return 2
    key = read_key(Path.cwd() / ".env", argv[0])
    if not key:
        print("mcp_headers: %s is not set in .env, connecting without a key" % argv[0], file=sys.stderr)
        print("{}")
        return 0
    print(json.dumps({"Authorization": "Bearer " + key}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
