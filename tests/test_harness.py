"""Tests for the harness ladder, mutation runner, protected-paths and stop hooks.
Run: python3 -m unittest tests/test_harness.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

TPL = Path(__file__).resolve().parent.parent / "template"
PY = sys.executable


def project(config=None, floor=None):
    d = Path(tempfile.mkdtemp())
    shutil.copytree(TPL / "harness", d / "harness")
    (d / ".agents").mkdir()
    (d / "harness" / "harness.config.json").write_text(json.dumps(config or {}))
    if floor is not None:
        (d / "harness" / "floor.json").write_text(json.dumps(floor))
    return d


def ci(d, *args):
    p = subprocess.run([PY, str(d / "harness" / "ci.py"), *args], cwd=d, capture_output=True, text=True)
    return p.returncode, p.stdout


class Ladder(unittest.TestCase):
    def test_quick_green_with_counted_tests(self):
        d = project({"static": "true", "unit": "echo 7 passed", "unit_count_pattern": r"(\d+) passed"})
        code, out = ci(d, "--quick")
        self.assertEqual(code, 0); self.assertIn("STATIC_OK", out); self.assertIn("UNIT_PASSED tests=7", out); self.assertIn("GATE_OK mode=quick", out)

    def test_zero_tests_is_not_a_pass(self):
        d = project({"unit": "echo 0 passed", "unit_count_pattern": r"(\d+) passed"})
        code, out = ci(d, "--quick")
        self.assertNotEqual(code, 0); self.assertIn("GATE_FAILED: unit", out)

    def test_missing_count_pattern_fails(self):
        d = project({"unit": "echo ok", "unit_count_pattern": ""})
        self.assertNotEqual(ci(d, "--quick")[0], 0)

    def test_absent_rungs_are_loud(self):
        code, out = ci(project({}), "--quick")
        self.assertEqual(code, 0); self.assertIn("STATIC_SKIPPED", out); self.assertIn("UNIT_SKIPPED", out)

    def test_ratchet_blocks_deleted_tests(self):
        d = project({"unit": "echo 5 passed", "unit_count_pattern": r"(\d+) passed"}, {"unit_tests": 9})
        code, out = ci(d, "--quick")
        self.assertNotEqual(code, 0); self.assertIn("RATCHET", out)

    def test_timeout_is_a_failure(self):
        d = project({"static": "sleep 5", "static_timeout_s": 1})
        code, out = ci(d, "--quick")
        self.assertNotEqual(code, 0); self.assertIn("TIMEOUT", out)

    def scanner_bin(self, name, script):
        b = Path(tempfile.mkdtemp())
        (b / name).write_text("#!/bin/sh\n" + script + "\n")
        (b / name).chmod(0o755)
        return b

    def test_scanner_rungs_skip_loudly_without_the_program_and_fail_on_a_finding(self):
        cfg = {"secrets": "np-test-gitleaks git .", "deps": "np-test-osv scan source -r ."}
        env = dict(os.environ, PATH="/usr/bin:/bin")
        d = project(cfg)
        p = subprocess.run([PY, str(d / "harness/ci.py")], cwd=d, capture_output=True, text=True, env=env)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("SECRETS_SKIPPED np-test-gitleaks is not installed", p.stdout)
        self.assertIn("DEPS_SKIPPED np-test-osv is not installed", p.stdout)
        self.assertIn("skipped=static,secrets,design,unit,deps,e2e", p.stdout)
        clean = self.scanner_bin("np-test-gitleaks", "exit 0")
        (clean / "np-test-osv").write_text("#!/bin/sh\nexit 0\n"); (clean / "np-test-osv").chmod(0o755)
        p = subprocess.run([PY, str(d / "harness/ci.py")], cwd=d, capture_output=True, text=True,
                           env=dict(os.environ, PATH=f"{clean}:/usr/bin:/bin"))
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("SECRETS_OK", p.stdout); self.assertIn("DEPS_OK", p.stdout)
        leak = self.scanner_bin("np-test-gitleaks", "echo 'leaks found: 1'; exit 1")
        p = subprocess.run([PY, str(d / "harness/ci.py"), "--quick"], cwd=d, capture_output=True, text=True,
                           env=dict(os.environ, PATH=f"{leak}:/usr/bin:/bin"))
        self.assertNotEqual(p.returncode, 0); self.assertIn("GATE_FAILED: secrets", p.stdout); self.assertNotIn("DEPS", p.stdout)

    def test_full_mode_runs_e2e_and_reports_absent_mutations(self):
        d = project({"e2e": "true"})
        code, out = ci(d)
        self.assertEqual(code, 0); self.assertIn("E2E_PASSED", out); self.assertIn("MUTATIONS_ABSENT", out); self.assertIn("GATE_OK mode=full", out)


class Mutations(unittest.TestCase):
    def repo(self, gate_check):
        d = project({"static": gate_check})
        (d / "src.py").write_text("LIMIT = 25\n")
        (d / "harness" / "mutations" / "defects.json").write_text(json.dumps({"gate": f'"{PY}" harness/ci.py --quick', "defects": [
            {"id": "limit", "file": "src.py", "find": "LIMIT = 25", "replace": "LIMIT = 100", "why": "x"}]}))
        run = lambda *a: subprocess.run(a, cwd=d, capture_output=True, check=True)
        run("git", "init", "-q", "-b", "main"); run("git", "config", "user.email", "t@t"); run("git", "config", "user.name", "t")
        run("git", "add", "."); run("git", "commit", "-qm", "init")
        return d

    def mutate(self, d):
        p = subprocess.run([PY, str(d / "harness" / "mutations" / "run.py")], cwd=d, capture_output=True, text=True)
        return p.returncode, p.stdout

    def test_defect_caught_when_gate_checks_the_value(self):
        d = self.repo(f'grep -q "LIMIT = 25" src.py')
        code, out = self.mutate(d)
        self.assertEqual(code, 0); self.assertIn("CAUGHT limit", out); self.assertIn("MUTATIONS_CAUGHT=1", out)
        self.assertEqual((d / "src.py").read_text(), "LIMIT = 25\n")  # restored

    def test_escape_fails_the_run_and_restores(self):
        d = self.repo("true")
        code, out = self.mutate(d)
        self.assertNotEqual(code, 0); self.assertIn("ESCAPED limit", out)
        self.assertEqual((d / "src.py").read_text(), "LIMIT = 25\n")

    def test_dirty_tree_is_refused(self):
        d = self.repo("true"); (d / "src.py").write_text("changed\n")
        code, out = self.mutate(d)
        self.assertEqual(code, 2); self.assertIn("MUTATIONS_REFUSED", out)


def hook(name, payload):
    p = subprocess.run([PY, str(TPL / ".agents" / "hooks" / name)], input=json.dumps(payload), capture_output=True, text=True)
    return p.returncode, p.stderr


class Hooks(unittest.TestCase):
    def root(self, paths=None):
        d = Path(tempfile.mkdtemp()); (d / ".agents").mkdir()
        if paths is not None:
            (d / ".agents" / "protected-paths.json").write_text(json.dumps({"paths": paths}))
        return d

    def test_protected_edit_blocked(self):
        d = self.root(["MISSION.md", ".github/**", "harness/floor.json"])
        for f in ("MISSION.md", ".github/workflows/ci.yml", "harness/floor.json"):
            self.assertEqual(hook("pre_tool_use_protected.py", {"tool_name": "Edit", "tool_input": {"file_path": str(d / f)}, "cwd": str(d)})[0], 2, f)

    def test_unprotected_edit_allowed(self):
        d = self.root(["MISSION.md"])
        self.assertEqual(hook("pre_tool_use_protected.py", {"tool_name": "Write", "tool_input": {"file_path": str(d / "src/app.py")}, "cwd": str(d)})[0], 0)

    def test_no_config_allows_everything(self):
        d = self.root()
        self.assertEqual(hook("pre_tool_use_protected.py", {"tool_name": "Write", "tool_input": {"file_path": str(d / "MISSION.md")}, "cwd": str(d)})[0], 0)

    def test_bash_write_to_protected_blocked_but_read_allowed(self):
        d = self.root(["harness/floor.json"])
        self.assertEqual(hook("pre_tool_use_protected.py", {"tool_name": "Bash", "tool_input": {"command": "echo '{}' > harness/floor.json"}, "cwd": str(d)})[0], 2)
        self.assertEqual(hook("pre_tool_use_protected.py", {"tool_name": "Bash", "tool_input": {"command": "cat harness/floor.json"}, "cwd": str(d)})[0], 0)

    def test_stop_file_blocks_everything_including_from_subfolders(self):
        d = self.root(); (d / ".agent-stop").touch(); (d / "sub").mkdir()
        self.assertEqual(hook("pre_tool_use_stop.py", {"tool_name": "Read", "tool_input": {}, "cwd": str(d / "sub")})[0], 2)
        (d / ".agent-stop").unlink()
        self.assertEqual(hook("pre_tool_use_stop.py", {"tool_name": "Read", "tool_input": {}, "cwd": str(d)})[0], 0)


if __name__ == "__main__":
    unittest.main()
