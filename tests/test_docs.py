"""The numbers the README states about template/ must match template/: they drifted twice (17 commands, 38 skills
while the folders held 18 and 42). Run: python3 -m unittest tests/test_docs.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text()
TPL = ROOT / "template/.agents"


def stated(pattern):
    m = re.search(pattern, README)
    assert m, "README no longer states %s" % pattern
    return int(m.group(1))


COMMANDS = re.findall(r'"([\w-]+)"', re.search(r"^COMMANDS = \[(.*)\]$", (TPL / "scripts/menu.py").read_text(encoding="utf-8"), re.M).group(1))


class ReadmeCounts(unittest.TestCase):
    def test_command_count(self):
        self.assertEqual(stated(r"(\d+) быстрых команд"), len(COMMANDS))

    def test_skill_count(self):
        self.assertEqual(stated(r"(\d+) skills"), len(list(TPL.glob("skills/*/SKILL.md"))))

    def test_hook_count(self):
        hooks = [p for p in (TPL / "hooks").glob("*.py") if p.name.startswith(("pre_tool_use_", "post_tool_use_", "session_start_", "stop_", "trace"))]
        self.assertEqual(stated(r"(\d+) хуков"), len(hooks))

    def test_every_command_is_in_the_readme_table(self):
        for c in COMMANDS:
            self.assertIn("`/%s" % c, README, c)


if __name__ == "__main__":
    unittest.main()
