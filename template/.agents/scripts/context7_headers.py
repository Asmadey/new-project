#!/usr/bin/env python3
"""headersHelper for the context7 MCP server (see `.mcp.json`).

Claude Code runs this in the project directory when it connects the server and merges the JSON it
prints into the request headers (https://code.claude.com/docs/en/mcp, "Use dynamic headers"). The key
is read from the project's `.env` (variable CONTEXT7_API_KEY), as text: the file is never executed.
Claude Code strips credential-looking variables from the helper's environment, so a file is the way.

The hosted server takes the key as `Authorization: Bearer <key>` (context7's own Claude Code setup).
No key: prints `{}` and one line to stderr, the server then asks for sign-in or serves the free tier.
The key is printed only inside the JSON on stdout and never in any message.
"""
import json
import re
import sys
from pathlib import Path

NAME = "CONTEXT7_API_KEY"
LINE = re.compile(r"^\s*(?:export\s+)?" + NAME + r"\s*=\s*(.*?)\s*$")


def read_key(env_file):
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    key = ""
    for line in lines:
        m = LINE.match(line)
        if m:
            value = m.group(1)
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            elif " #" in value:
                value = value.split(" #", 1)[0].rstrip()
            key = value.strip()  # the last assignment wins, as in a shell
    return key


def main():
    key = read_key(Path.cwd() / ".env")
    if not key:
        print("context7: %s is not set in .env, connecting without a key" % NAME, file=sys.stderr)
        print("{}")
        return 0
    print(json.dumps({"Authorization": "Bearer " + key}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
