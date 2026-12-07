"""The two GitHub workflows: tests of the base itself and the project gate shipped in the template.
Plain-text checks (no YAML parser is guaranteed). Run: python3 -m unittest tests/test_ci.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = ROOT / ".github/workflows/tests.yml"
GATE = ROOT / "template/.github/workflows/gate.yml"


class Workflows(unittest.TestCase):
    def test_both_run_the_same_commands_a_human_runs(self):
        self.assertIn("python3 -m unittest discover -s tests", BASE.read_text())
        self.assertIn("python3 harness/ci.py", GATE.read_text())

    def test_actions_are_pinned_to_a_full_commit_and_the_token_is_read_only(self):
        for f in (BASE, GATE):
            text = f.read_text()
            uses = re.findall(r"uses:\s*(\S+)", text)
            self.assertTrue(uses, f.name)
            for u in uses:
                self.assertRegex(u, r"@[0-9a-f]{40}$", "%s: %s is not pinned to a commit" % (f.name, u))
            self.assertRegex(text, r"permissions:\n  contents: read\n", f.name)
            self.assertIn("persist-credentials: false", text, f.name)
            self.assertNotRegex(text, r"pull_request_target", f.name)

    def test_both_can_be_started_by_hand_for_diagnosis(self):
        for f in (BASE, GATE):
            self.assertRegex(f.read_text(), r"\non:\n(?:  .*\n)*?  workflow_dispatch:\n", f.name)

    def test_kickoff_checks_that_the_first_push_really_started_the_workflow(self):
        kickoff = (ROOT / "template/.agents/skills/kickoff/SKILL.md").read_text()
        section = kickoff[kickoff.index("## Phase 5: the order matters"):kickoff.index("## Phase 6")]
        step = next(l for l in section.splitlines() if l.startswith("7. After the first push"))
        for needle in ("gh run list", "5 minutes", "CI не запускался", "actions/permissions", "gh workflow run gate", "Never merge on"):
            self.assertIn(needle, step)
        self.assertLess(section.index("6. README last"), section.index(step))

    def test_the_gate_installs_node_deps_from_the_lockfile_without_scripts(self):
        text = GATE.read_text()
        self.assertIn("npm ci --ignore-scripts", text)
        # project deps only from the lockfile; the one global install is a pinned CLI with scripts off
        for line in text.splitlines():
            if re.search(r"npm (install|i)\b", line):
                self.assertRegex(line.strip(), r"^npm install -g --ignore-scripts @[\w-]+/[\w-]+@\d+\.\d+\.\d+$")


if __name__ == "__main__":
    unittest.main()
