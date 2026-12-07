"""The /refine contract (template/.agents/skills/refine): its journal carries its own rules, and every
file the skill names as a target or as off-limits exists in the template, so the skill cannot drift
away from the layout it governs. Run: python3 -m unittest tests/test_refine.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import re, unittest
from pathlib import Path

TPL = Path(__file__).resolve().parent.parent / "template"


class Refine(unittest.TestCase):
    def test_journal_has_rules_and_no_nested_comments(self):
        text = (TPL / ".agents/refinements.md").read_text()
        for marker in ("Как заполнять:", "Когда обновлять:", "pending", "confirmed", "reverted"):
            self.assertIn(marker, text)
        start, end = text.index("<!--"), text.index("-->")
        self.assertNotIn("<!--", text[start + 4:end])

    def test_every_path_the_skill_names_exists(self):
        skill = (TPL / ".agents/skills/refine/SKILL.md").read_text()
        paths = set(re.findall(r"`((?:\.agents|\.claude|docs|harness)/[^`*<>]+?|AGENTS\.md|MISSION\.md)`", skill))
        self.assertGreaterEqual(len(paths), 6, paths)
        for rel in paths:
            if rel == ".agents/protected-paths.json":
                rel = ".agents/protected-paths.example.json"  # the human activates it in kickoff phase 5
            self.assertTrue((TPL / rel.rstrip("/")).exists(), rel)


if __name__ == "__main__":
    unittest.main()
