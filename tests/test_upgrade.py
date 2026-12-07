"""upgrade.py: an installed project gets newer base files, and never loses an edit it made itself.
Run: python3 -m unittest tests/test_upgrade.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import os, shutil, stat, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UPGRADE = ROOT / "upgrade.py"


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


class Fixture:
    """A tiny base with two commits of template/, and a project installed from the first one."""
    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.base, self.proj = self.tmp / "base", self.tmp / "proj"
        t = self.base / "template"
        for rel, text in {".agents/hooks/guard.py": "guard v1\n", ".agents/skills/qa/SKILL.md": "qa v1\n", "AGENTS.md": "rules v1\n",
                          ".claude/settings.json": "{}\n", "harness/ci.py": "ci v1\n"}.items():
            (t / rel).parent.mkdir(parents=True, exist_ok=True); (t / rel).write_text(text)
        os.chmod(t / "harness/ci.py", 0o755)
        os.symlink("../.agents/skills", t / ".claude/skills")
        git(self.base, "init", "-q"); git(self.base, "add", "-A"); git(self.base, "commit", "-q", "-m", "v1")
        shutil.copytree(t, self.proj, symlinks=True)
        (t / ".agents/hooks/guard.py").write_text("guard v2\n")
        (t / ".agents/skills/qa/SKILL.md").write_text("qa v2\n")
        (t / "AGENTS.md").write_text("rules v2\n")
        (t / ".claude/settings.json").write_text('{"hooks": 1}\n')
        (t / "harness/ci.py").write_text("ci v2\n")
        (t / ".agents/scripts").mkdir(); (t / ".agents/scripts/env_check.py").write_text("new\n")
        git(self.base, "add", "-A"); git(self.base, "commit", "-q", "-m", "v2")

    def run(self, *flags, proj=None):
        p = subprocess.run([sys.executable, str(UPGRADE), str(self.base), str(proj or self.proj), *flags], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr


class Upgrade(unittest.TestCase):
    def test_dry_run_reports_and_writes_nothing(self):
        f = Fixture()
        code, out = f.run()
        self.assertEqual(code, 0, out)
        self.assertIn("UPGRADE_UPDATED .agents/hooks/guard.py", out); self.assertIn("UPGRADE_ADDED .agents/scripts/env_check.py", out)
        self.assertIn("UPGRADE_DRY_RUN", out)
        self.assertEqual((f.proj / ".agents/hooks/guard.py").read_text(), "guard v1\n")
        self.assertFalse((f.proj / ".agents/scripts/env_check.py").exists())

    def test_apply_updates_untouched_files_and_adds_missing_ones(self):
        f = Fixture()
        code, out = f.run("--apply")
        self.assertEqual(code, 0, out)
        self.assertEqual((f.proj / ".agents/hooks/guard.py").read_text(), "guard v2\n")
        self.assertEqual((f.proj / ".agents/scripts/env_check.py").read_text(), "new\n")
        self.assertTrue((f.proj / "harness/ci.py").stat().st_mode & stat.S_IXUSR, "the executable bit survives")
        self.assertTrue((f.proj / ".claude/skills").is_symlink())

    def test_a_base_file_the_project_edited_is_replaced_and_its_version_kept_aside(self):
        f = Fixture()
        (f.proj / ".agents/skills/qa/SKILL.md").write_text("qa v1 with my own line\n")
        code, out = f.run("--apply")
        self.assertIn("UPGRADE_REPLACED .agents/skills/qa/SKILL.md", out)
        self.assertEqual((f.proj / ".agents/skills/qa/SKILL.md").read_text(), "qa v2\n")
        self.assertEqual((f.proj / ".agents/skills/qa/SKILL.md.upgrade-bak").read_text(), "qa v1 with my own line\n")

    def test_the_test_command_of_the_hook_survives_the_replacement(self):
        f = Fixture()
        (f.base / "template/.agents/hooks/guard.py").write_text('x = 1\nTEST_COMMAND = ""\n')
        git(f.base, "add", "-A"); git(f.base, "commit", "-q", "-m", "v3")
        (f.proj / ".agents/hooks/guard.py").write_text('x = 0\nTEST_COMMAND = "npm test"\n')
        f.run("--apply")
        self.assertEqual((f.proj / ".agents/hooks/guard.py").read_text(), 'x = 1\nTEST_COMMAND = "npm test"\n')

    def test_project_state_is_kept_without_a_new_file(self):
        f = Fixture()
        (f.proj / "AGENTS.md").write_text("rules v1, filled in by the project\n")
        code, out = f.run("--apply")
        self.assertIn("UPGRADE_KEPT AGENTS.md", out)
        self.assertEqual((f.proj / "AGENTS.md").read_text(), "rules v1, filled in by the project\n")
        self.assertFalse((f.proj / "AGENTS.md.new").exists())

    def test_a_second_run_changes_nothing(self):
        f = Fixture()
        (f.proj / ".claude/settings.json").write_text('{"graft": 1}\n')
        f.run("--apply")
        code, out = f.run("--apply")
        self.assertNotIn("UPGRADE_UPDATED", out); self.assertNotIn("UPGRADE_ADDED", out); self.assertNotIn("UPGRADE_REPLACED", out)
        self.assertEqual((f.proj / ".claude/settings.json").read_text(), '{"hooks": 1}\n')

    def test_refuses_a_base_without_history_and_a_folder_that_is_no_project(self):
        f = Fixture()
        shutil.rmtree(f.base / ".git")
        code, out = f.run()
        self.assertNotEqual(code, 0); self.assertIn("UPGRADE_ERROR", out)
        g = Fixture()
        empty = g.tmp / "empty"; empty.mkdir()
        code, out = g.run(proj=empty)
        self.assertNotEqual(code, 0); self.assertIn("UPGRADE_ERROR", out)


class Command(unittest.TestCase):
    def test_install_script_exposes_upgrade_and_refuses_the_base_itself(self):
        text = (ROOT / "install.sh").read_text()
        self.assertIn("--upgrade", text)
        p = subprocess.run(["bash", str(ROOT / "install.sh"), "--upgrade", str(ROOT)], capture_output=True, text=True,
                           env={**os.environ, "NEW_PROJECT_NO_UPDATE": "1"})
        self.assertNotEqual(p.returncode, 0); self.assertIn("сама база", p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
