"""scripts/release-public.sh: export of private main into a local clone of the public repo, one commit, no push."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import os, re, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts/release-public.sh"
UNIT = "import unittest\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        self.assertTrue(%s)\n"
EXCLUDED = re.findall(r'^  "([^"|]+)\|', SCRIPT.read_text(encoding="utf-8"), re.M)


def git(d, *a):
    return subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                          check=True, capture_output=True, text=True).stdout.strip()


class Release(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.src = self.tmp / "private"; self.dest = self.tmp / "public"; self.shim = self.tmp / "shim"
        files = {"README.md": "public readme\n", "tests/test_ok.py": UNIT % "True",
                 "template/.env.example": "KEY=\n"}
        for rel in EXCLUDED:
            files[rel.rstrip("/") + ("/notes.md" if rel.endswith("/") else "")] = "internal\n"
        for rel, text in files.items():
            (self.src / rel).parent.mkdir(parents=True, exist_ok=True); (self.src / rel).write_text(text)
        git(self.src, "init", "-q", "-b", "main"); self.commit_all("base")
        self.dest.mkdir(); git(self.dest, "init", "-q", "-b", "main")
        self.shim.mkdir(); self.gitleaks(0)

    def gitleaks(self, code):
        (self.shim / "gitleaks").write_text("#!/bin/sh\necho fake gitleaks\nexit %d\n" % code)
        (self.shim / "gitleaks").chmod(0o755)

    def commit_all(self, msg):
        git(self.src, "add", "-A"); git(self.src, "commit", "-q", "-m", msg)

    def plant(self, rel, text):
        (self.src / rel).parent.mkdir(parents=True, exist_ok=True); (self.src / rel).write_text(text); self.commit_all("plant")

    def run_script(self, *extra):
        env = {**os.environ, "RELEASE_SRC": str(self.src), "PATH": str(self.shim) + os.pathsep + os.environ["PATH"],
               "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        p = subprocess.run(["bash", str(SCRIPT), str(self.dest), *extra], env=env, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def commits(self):
        r = subprocess.run(["git", "-C", str(self.dest), "rev-list", "--count", "HEAD"], capture_output=True, text=True)
        return int(r.stdout.strip() or 0) if r.returncode == 0 else 0

    def test_one_commit_without_internal_files_and_without_push(self):
        code, out = self.run_script()
        self.assertEqual(code, 0, out)
        sha = git(self.src, "rev-parse", "HEAD")[:12]
        self.assertRegex(git(self.dest, "log", "-1", "--format=%s"), r"^Release \d{4}-\d{2}-\d{2} \(%s\)$" % sha)
        self.assertEqual(self.commits(), 1)
        tracked = set(git(self.dest, "ls-files").splitlines())
        self.assertEqual(tracked, {"README.md", "tests/test_ok.py", "template/.env.example"})
        self.assertEqual(git(self.dest, "remote"), "")
        self.assertIn("Push не делался", out)

    def test_machine_ignore_rules_do_not_drop_exported_files(self):
        self.plant("template/.bb/AGENTS.md", "x\n")
        (self.dest / ".git/info/exclude").write_text(".bb/\n")
        code, out = self.run_script()
        self.assertEqual(code, 0, out)
        self.assertIn("template/.bb/AGENTS.md", git(self.dest, "ls-files").splitlines())

    def test_second_release_replaces_the_tree(self):
        self.assertEqual(self.run_script()[0], 0)
        (self.src / "README.md").unlink(); self.plant("NEW.md", "new\n")
        code, out = self.run_script()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.commits(), 2)
        self.assertNotIn("README.md", git(self.dest, "ls-files").splitlines())

    def assert_refused(self, needle):
        code, out = self.run_script()
        self.assertNotEqual(code, 0, out)
        self.assertIn(needle, out)
        self.assertEqual(self.commits(), 0, "the public clone must stay untouched")

    def test_env_file_is_refused(self):
        self.plant("template/.env", "KEY=x\n"); self.assert_refused("файлы окружения")

    def test_personal_path_is_refused(self):
        self.plant("docs/notes.md", "see /Users/bob/project\n"); self.assert_refused("личные пути")

    def test_gitleaks_finding_is_refused(self):
        self.gitleaks(1); self.assert_refused("gitleaks")

    def test_failing_tests_are_refused(self):
        self.plant("tests/test_bad.py", UNIT % "False"); self.assert_refused("тесты в выгрузке упали")

    def test_stale_exclude_list_is_refused(self):
        git(self.src, "rm", "-q", "-r", EXCLUDED[0].rstrip("/")); self.commit_all("drop")
        self.assert_refused("список EXCLUDE устарел")

    def test_dirty_public_clone_is_refused(self):
        (self.dest / "stray.txt").write_text("x\n"); self.assert_refused("незакоммиченные")

    def test_the_real_repo_passes_the_personal_path_check(self):
        """The check must not trip on the base itself (its allowlist names this script and this test)."""
        allow = re.findall(r'^  "([^"]+)"\s+#', SCRIPT.read_text(encoding="utf-8"), re.M)
        files = subprocess.run(["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True).stdout.splitlines()
        if not files:
            self.skipTest("not a git checkout (inside a release export)")
        hits = subprocess.run(["git", "-C", str(ROOT), "grep", "-lI", "-e", "/Users/", "-e", "Users-[A-Za-z]"],
                              capture_output=True, text=True).stdout.split()
        excluded = [e.rstrip("/") for e in EXCLUDED]
        hits = [h for h in hits if not any(h == e or h.startswith(e + "/") for e in excluded)]
        self.assertEqual(sorted(set(hits) - set(allow)), [])

    def test_every_exclusion_has_a_reason(self):
        self.assertTrue(EXCLUDED)
        for line in re.findall(r'^  "([^"]+)"$', SCRIPT.read_text(encoding="utf-8"), re.M):
            if "|" in line:
                self.assertGreater(len(line.split("|", 1)[1].strip()), 10, line)


if __name__ == "__main__":
    unittest.main()
