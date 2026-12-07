"""Frontmatter contract for every skill the base ships (Agent Skills standard, as prime-agent's
skill-creator states it): a skill with an empty description is silently never loaded, a name that
does not match its folder routes under another name, and a description without a trigger is never
chosen. Run: python3 -m unittest tests/test_skills.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, re, unittest
from pathlib import Path

TPL = Path(__file__).resolve().parent.parent / "template"
TRIGGER = re.compile(r"\b(use|used|when|before|after|load|run)\b|когда|используй|перед|после", re.I)
# Vendored skills stay byte-identical to their audit (tests/test_gates.py), so their known gaps are
# listed here instead of edited; a NEW gap in any skill fails. Fix upstream, re-audit, then drop the entry.
VENDORED_GAPS = {}  # magicui, react-native-skills and shadcn had gaps; they are now fetched from upstream (catalog external)


def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return None
    head = text[3:text.find("\n---", 3)]
    meta, key = {}, None
    for line in head.splitlines():
        m = re.match(r"^([A-Za-z-]+):[ \t]*(.*)$", line)
        if m:
            key, value = m.group(1), m.group(2).strip()
            meta[key] = "" if value in (">", ">-", "|", "|-") else value.strip("\"'")
        elif key and line.startswith((" ", "\t")):
            meta[key] = (meta[key] + " " + line.strip()).strip()
    return meta


def skills():
    for f in sorted(list((TPL / ".agents/skills").glob("*/SKILL.md")) + list((TPL / ".agents/skills").glob("*/SKILL.md"))):
        yield f.parent.name, f, frontmatter(f)


class SkillContract(unittest.TestCase):
    def gaps(self, folder, meta):
        found = set()
        if meta.get("name") != folder:
            found.add("name")
        # A skill with disable-model-invocation is never chosen by the model, only run by name, so it needs no trigger.
        manual_only = meta.get("disable-model-invocation") == "true"
        if not manual_only and not TRIGGER.search(meta.get("description", "")):
            found.add("trigger")
        return found

    def test_every_skill_loads(self):
        for folder, f, meta in skills():
            self.assertIsNotNone(meta, "%s: no frontmatter" % f)
            self.assertTrue(meta.get("description"), "%s: empty description, the skill is silently not loaded" % folder)
            self.assertLessEqual(len(meta["description"]), 1024, folder)
            self.assertRegex(meta.get("name", ""), r"^[a-z0-9]+(-[a-z0-9]+)*$", folder)
            self.assertLessEqual(len(meta["name"]), 64, folder)

    def test_names_match_folders_and_descriptions_say_when(self):
        for folder, f, meta in skills():
            self.assertEqual(self.gaps(folder, meta), VENDORED_GAPS.get(folder, set()),
                             "%s: frontmatter gaps changed; fix the skill (own) or the audit list (vendored)" % folder)

    def test_known_gaps_are_only_for_audited_vendor_skills(self):
        audited = {json.loads(l)["name"] for l in (TPL / ".agents/skill-audits/ledger.jsonl").read_text().splitlines()}
        for folder, expected in VENDORED_GAPS.items():
            if expected:
                self.assertIn(folder, audited, "%s is ours: fix its SKILL.md instead of listing it" % folder)


class SkillIndex(unittest.TestCase):
    """template/.agents/skills/INDEX.md is the human-readable catalog; it must not rot."""
    INDEX = TPL / ".agents/skills/INDEX.md"

    def listed(self):
        return set(re.findall(r"^\| `([a-z0-9-]+)` \|", self.INDEX.read_text(encoding="utf-8"), re.M))

    def test_every_skill_and_mod_is_in_the_catalog_and_nothing_else(self):
        root = TPL / ".agents/skills"
        on_disk = {d.name for d in root.iterdir() if d.is_dir() and ((d / "SKILL.md").exists() or (d / ".claude-plugin/plugin.json").exists())}
        listed = self.listed()
        self.assertEqual(sorted(on_disk - listed), [], "skills missing from INDEX.md")
        self.assertEqual(sorted(listed - on_disk), [], "INDEX.md lists skills that do not exist")

    def test_catalog_origin_matches_the_audit_ledger(self):
        ledger = {json.loads(l)["name"] for l in (TPL / ".agents/skill-audits/ledger.jsonl").read_text().splitlines() if l.strip()}
        rows = dict(re.findall(r"^\| `([a-z0-9-]+)` \|.*\| (аудит|база) \|$", self.INDEX.read_text(encoding="utf-8"), re.M))
        for name in ledger:
            self.assertEqual(rows.get(name), "аудит", "%s is in the ledger but not marked 'аудит'" % name)
        for name, origin in rows.items():
            if origin == "аудит":
                self.assertIn(name, ledger, "%s is marked 'аудит' but has no audit entry" % name)


if __name__ == "__main__":
    unittest.main()
