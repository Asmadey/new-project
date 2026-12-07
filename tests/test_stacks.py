"""Tests for the per-stack gate presets (template/harness/stacks.json) and the optional design rung of
harness/ci.py. Run: python3 -m unittest tests/test_stacks.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "template"
PRESETS = json.loads((TPL / "harness/stacks.json").read_text())["presets"]


class Presets(unittest.TestCase):
    def test_every_runner_preset_counts_tests_with_a_working_pattern(self):
        for name, p in PRESETS.items():
            if "unit" not in p:
                continue
            for key in ("static", "unit", "unit_count_pattern", "sample_output", "install"):
                self.assertTrue(p.get(key), "%s: %s is empty" % (name, key))
            m = re.search(p["unit_count_pattern"], p["sample_output"])
            self.assertTrue(m and m.group(1).isdigit() and int(m.group(1)) > 0, "%s: pattern does not read a count from its own sample" % name)

    def test_node_tools_install_pinned_by_lockfile_with_install_scripts_off(self):
        for name, p in PRESETS.items():
            if p["install"].startswith("npm "):
                self.assertIn("--ignore-scripts", p["install"], name)
                self.assertNotIn("@latest", p["install"], name)
                for key in ("static", "unit", "design"):
                    if key in p:
                        self.assertNotIn("@latest", p[key], name)
                        self.assertIn("--no-install", p[key], "%s.%s must run the locked copy, not fetch one" % (name, key))

    def test_the_design_preset_turns_telemetry_off_and_names_a_pinned_version(self):
        p = PRESETS["design"]
        self.assertIn("DO_NOT_TRACK=1", p["design"])
        self.assertRegex(p["install"], r"impeccable@\d+\.\d+\.\d+")

    def test_config_has_the_design_key_and_kickoff_points_at_the_presets(self):
        cfg = json.loads((TPL / "harness/harness.config.json").read_text())
        self.assertEqual(cfg["design"], "")
        kickoff = (TPL / ".agents/skills/kickoff/SKILL.md").read_text()
        self.assertIn("harness/stacks.json", kickoff); self.assertIn("DESIGN_OK", kickoff)
        self.assertIn("`stacks.json`", (TPL / "harness/README.md").read_text())
        self.assertIn("`design`", (TPL / ".agents/skills/total-review/SKILL.md").read_text())


class DesignRung(unittest.TestCase):
    def gate(self, design):
        proj = Path(tempfile.mkdtemp()).resolve()
        (proj / "harness").mkdir()
        for name in ("ci.py", "floor.json"):
            shutil.copy(TPL / "harness" / name, proj / "harness" / name)
        cfg = json.loads((TPL / "harness/harness.config.json").read_text())
        cfg["design"] = design
        (proj / "harness/harness.config.json").write_text(json.dumps(cfg))
        p = subprocess.run([sys.executable, str(proj / "harness/ci.py"), "--quick"], capture_output=True, text=True, cwd=proj)
        return p.returncode, p.stdout

    def test_empty_command_is_skipped_loudly(self):
        code, out = self.gate("")
        self.assertIn("DESIGN_SKIPPED", out); self.assertNotIn("DESIGN_OK", out)

    def test_a_green_gate_names_the_rungs_it_skipped(self):
        code, out = self.gate("")
        self.assertEqual(code, 0, out)
        self.assertIn("GATE_OK mode=quick skipped=static,secrets,design,unit", out)
        code, out = self.gate("exit 0")
        self.assertIn("GATE_OK mode=quick skipped=static,secrets,unit", out)

    def test_a_clean_run_prints_the_positive_marker(self):
        code, out = self.gate("exit 0")
        self.assertIn("DESIGN_OK", out); self.assertNotIn("GATE_FAILED: design", out)

    def test_findings_make_the_gate_red_and_name_the_rung(self):
        code, out = self.gate("echo found-something; exit 2")
        self.assertEqual(code, 1, out)
        self.assertIn("GATE_FAILED: design", out); self.assertIn("found-something", out); self.assertNotIn("DESIGN_OK", out)


class CountUnderColour(unittest.TestCase):
    """The first real GitHub run of gate.yml failed with UNIT_ERROR 0 tests: vitest coloured its summary
    on Actions, so `Tests\\s+(\\d+) passed` could not see the number between the escape codes."""
    def gate(self, command):
        proj = Path(tempfile.mkdtemp()).resolve()
        (proj / "harness").mkdir()
        for name in ("ci.py", "floor.json"):
            shutil.copy(TPL / "harness" / name, proj / "harness" / name)
        cfg = json.loads((TPL / "harness/harness.config.json").read_text())
        cfg.update(unit=command, unit_count_pattern=r"Tests\s+(\d+) passed")
        (proj / "harness/harness.config.json").write_text(json.dumps(cfg))
        p = subprocess.run([sys.executable, str(proj / "harness/ci.py"), "--quick"], capture_output=True, text=True, cwd=proj)
        return p.returncode, p.stdout

    def test_a_coloured_summary_is_counted(self):
        coloured = r"printf '\033[2m      Tests \033[22m \033[1m\033[32m3 passed\033[39m\033[22m\033[90m (3)\033[39m\n'"
        code, out = self.gate(coloured)
        self.assertEqual(code, 0, out)
        self.assertIn("UNIT_PASSED tests=3", out)

    def test_a_plain_summary_still_counts_and_zero_still_fails(self):
        code, out = self.gate("echo '      Tests  5 passed (5)'")
        self.assertIn("UNIT_PASSED tests=5", out)
        code, out = self.gate("echo 'nothing ran'")
        self.assertEqual(code, 1, out); self.assertIn("UNIT_ERROR", out)
        self.assertIn("nothing ran", out, "a zero count must show what the runner printed, or the cause is a guess")


if __name__ == "__main__":
    unittest.main()
