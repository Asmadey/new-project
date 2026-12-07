"""Tests for the review-sweep mechanics (template/.agents/scripts/sweep.py) used by /total-review.
Run: python3 -m unittest tests/test_sweep.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path

CLI = Path(__file__).resolve().parent.parent / "template/.agents/scripts/sweep.py"
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=ENV)


class Sweep(unittest.TestCase):
    def setUp(self):
        self.repo = Path(tempfile.mkdtemp()).resolve()
        git(self.repo, "init", "-q", "-b", "main")
        (self.repo / "old.py").write_text("x = 1\n")
        (self.repo / "gone.py").write_text("y = 2\n")
        git(self.repo, "add", "-A"); git(self.repo, "commit", "-qm", "base")
        git(self.repo, "checkout", "-qb", "feature")

    def change(self, n):
        for i in range(n):
            (self.repo / ("src_%02d.py" % i)).write_text("v = %d\n" % i)
        (self.repo / "package-lock.json").write_text("{}\n")
        (self.repo / "logo.png").write_bytes(b"\x89PNG\x00\x01\x02")
        (self.repo / "gone.py").unlink()
        git(self.repo, "mv", "old.py", "renamed.py")
        git(self.repo, "add", "-A"); git(self.repo, "commit", "-qm", "work")

    def cli(self, *args):
        p = subprocess.run([sys.executable, str(CLI), *args], cwd=self.repo, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def start(self, *extra):
        code, out = self.cli("start", *extra)
        self.assertEqual(code, 0, out)
        run = Path(re.search(r"dir=(\S+)", out).group(1))
        return out, run, json.loads((run / "files.json").read_text())

    def test_big_diff_goes_per_file_without_noise(self):
        self.change(20)
        out, run, plan = self.start()
        self.assertIn("mode=sweep", out)
        self.assertEqual(plan["base"], "main")
        self.assertEqual(sorted(plan["files"]), sorted(["src_%02d.py" % i for i in range(20)] + ["renamed.py"]))
        self.assertEqual(sorted(plan["skipped"]), ["logo.png", "package-lock.json"])
        self.assertTrue(str(run).startswith(str(self.repo / ".crew/sweeps")))

    def test_small_diff_stays_single(self):
        self.change(3)
        out, _, plan = self.start()
        self.assertIn("mode=single", out)
        self.assertEqual(self.start("--threshold", "2")[2]["mode"], "sweep")

    def test_merge_collects_findings_and_refuses_silence(self):
        self.change(3)
        _, run, plan = self.start()
        files = plan["files"]
        (run / "1.txt").write_text("%s: clean\n" % files[0])
        (run / "2.txt").write_text("%s: off-by-one in the loop bound\n" % files[1])
        code, out = self.cli("merge", str(run))
        self.assertEqual(code, 1, out)
        result = json.loads(out)
        self.assertEqual(result, {"issues": [{"file": files[1], "finding": "off-by-one in the loop bound"}],
                                  "clean": 1, "missing": files[2:], "malformed": []})
        (run / "3.txt").write_text("some other file: clean\nsecond line\n")
        result = json.loads(self.cli("merge", str(run))[1])
        self.assertEqual((result["missing"], result["malformed"]), (files[3:], [files[2]]))
        for n, path in enumerate(files[2:], 3):
            (run / ("%d.txt" % n)).write_text("%s: Clean.\n" % path)
        code, out = self.cli("merge", str(run))
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["clean"], len(files) - 1)


if __name__ == "__main__":
    unittest.main()
