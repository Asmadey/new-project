#!/usr/bin/env python3
"""Check by NAME that variables are set in the project's `.env`, without ever printing a value.

    python3 .agents/scripts/env_check.py CONTEXT7_API_KEY [OTHER_NAME ...]
    python3 .agents/scripts/env_check.py --shape CONTEXT7_API_KEY

One line per name: `NAME: OK` (set, non-empty), `NAME: EMPTY` (assigned an empty value) or
`NAME: MISSING` (no assignment, or no `.env`). Exit 0 when every name is OK, 1 otherwise, 2 on a
bad argument. `--shape` adds, for each OK name with a known prefix (table below), whether the value starts with it,
its length and whether it holds whitespace: enough to tell "pasted wrong" from "rejected by the
server" without showing the value. The prefix is fixed in this file, not an argument, so the check
cannot be used to guess a value character by character. This is the lawful way to answer "is the key there?": the secrets hook blocks any
shell command that reads `.env` itself, so the agent runs this script instead. The file is read as
text and never executed; only the verdict leaves this process.
"""
import re
import sys
from pathlib import Path

NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
KNOWN_PREFIX = {"CONTEXT7_API_KEY": "ctx7sk"}


def read_values(env_file):
    """name -> value of the last assignment, as in a shell. Values stay inside this process."""
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    values = {}
    for line in lines:
        m = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
        if not m:
            continue
        value = m.group(2)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        values[m.group(1)] = value.strip()
    return values


def shape(name, value):
    prefix = KNOWN_PREFIX.get(name)
    if prefix is None:
        return ""
    return " (SHAPE prefix=%s length=%d whitespace=%s)" % (
        "yes" if value.startswith(prefix) else "no", len(value), "yes" if re.search(r"\s", value) else "no")


def main(argv):
    names = argv[1:]
    with_shape = names[:1] == ["--shape"]
    if with_shape:
        names = names[1:]
    if not names or not all(NAME.match(n) for n in names):
        print("usage: env_check.py [--shape] NAME [NAME ...]  (names only, e.g. CONTEXT7_API_KEY)", file=sys.stderr)
        return 2
    values = read_values(Path.cwd() / ".env")
    ok = True
    for name in names:
        if name not in values:
            print("%s: MISSING" % name)
            ok = False
        elif not values[name]:
            print("%s: EMPTY" % name)
            ok = False
        else:
            print("%s: OK%s" % (name, shape(name, values[name]) if with_shape else ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
