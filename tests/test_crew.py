"""Tests for the manager-mode ledger (template/.agents/scripts/crew.py).
Run: python3 -m unittest tests/test_crew.py -v
Each test builds a throwaway git repository with a linked worktree, the way the manager's
workers run, and drives crew.py as a worker and as the manager would."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CREW = ROOT / "template/.agents/scripts/crew.py"
HOOK = ROOT / "template/.agents/hooks/session_start_context.py"


def git(cwd, *args):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t"})


class Repo:
    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.main = self.tmp / "main"
        self.main.mkdir()
        git(self.main, "init", "-q", "-b", "main")
        (self.main / "a.txt").write_text("a\n")
        git(self.main, "add", "-A"); git(self.main, "commit", "-qm", "init")
        self.wt = self.tmp / "wt"
        git(self.main, "worktree", "add", "-q", "-b", "fix-login", str(self.wt))

    def crew(self, *args, cwd=None):
        env = {k: v for k, v in os.environ.items() if k != "CREW_ROOT"}
        p = subprocess.run([sys.executable, str(CREW), *args], cwd=cwd or self.main, capture_output=True, text=True, env=env)
        return p.returncode, p.stdout + p.stderr


class Ledger(unittest.TestCase):
    def test_worker_in_its_worktree_writes_to_the_main_ledger(self):
        r = Repo()
        self.assertEqual(r.crew("new", "fix-login", "--kind", "ship", "--intent", "почини вход")[0], 0)
        code, out = r.crew("status", "fix-login", "working", "bug reproduced", cwd=r.wt)
        self.assertEqual(code, 0, out)
        log = (r.main / ".crew/fix-login/status.log").read_text()
        self.assertRegex(log, r"^\S+ working: bug reproduced\n$")
        self.assertFalse((r.wt / ".crew").exists())
        self.assertEqual(json.loads((r.main / ".crew/fix-login/meta.json").read_text())["intent"], "почини вход")

    def test_decision_stays_open_until_resolved_with_its_key(self):
        r = Repo(); r.crew("new", "t1", "--kind", "ship")
        r.crew("status", "t1", "needs-decision", "A or B?", "--key", "pick")
        r.crew("status", "t1", "blocked", "no creds")
        r.crew("status", "t1", "done", "finished anyway")
        out = r.crew("board")[1]
        self.assertIn("t1 key=pick [needs-decision]: A or B?", out)
        self.assertIn("t1 [blocked]: no creds", out)
        r.crew("status", "t1", "resolved", "A", "--key", "pick")
        out = r.crew("board")[1]
        self.assertNotIn("A or B?", out)
        self.assertIn("no creds", out)
        r.crew("status", "t1", "resolved", "creds given")
        self.assertNotIn("Открытые решения", r.crew("board")[1])

    def test_close_refuses_unlanded_work_and_keeps_the_copy(self):
        r = Repo(); r.crew("new", "fix-login", "--kind", "ship")
        r.crew("set", "fix-login", "branch=fix-login", "worktree=%s" % r.wt)
        (r.wt / "b.txt").write_text("b\n")
        code, out = r.crew("close", "fix-login")
        self.assertEqual(code, 1); self.assertIn("CREW_REFUSED", out); self.assertIn("незакоммиченные", out)
        git(r.wt, "add", "-A"); git(r.wt, "commit", "-qm", "fix")
        code, out = r.crew("close", "fix-login")
        self.assertEqual(code, 1); self.assertIn("коммит(ов), которых нет в main", out)
        self.assertTrue((r.wt / "b.txt").is_file())
        git(r.main, "merge", "-q", "--ff-only", "fix-login")
        code, out = r.crew("close", "fix-login")
        self.assertEqual(code, 0, out); self.assertIn("CREW_CLOSED", out); self.assertIn("git worktree remove", out)
        self.assertTrue(r.wt.is_dir(), "close never deletes the copy itself")
        self.assertIn("CREW_EMPTY", r.crew("board")[1])

    def test_discard_needs_a_stated_reason_and_is_recorded(self):
        r = Repo(); r.crew("new", "x", "--kind", "ship"); r.crew("set", "x", "worktree=%s" % r.wt)
        (r.wt / "junk").write_text("1")
        code, out = r.crew("close", "x", "--discard", "человек сказал выбросить в чате")
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads((r.main / ".crew/x/meta.json").read_text())["discarded"], "человек сказал выбросить в чате")

    def test_scout_closes_only_with_a_report(self):
        r = Repo(); r.crew("new", "why-slow", "--kind", "scout")
        r.crew("status", "why-slow", "done", "found it")
        self.assertIn("done без report.md", r.crew("board")[1])
        self.assertEqual(r.crew("close", "why-slow")[0], 1)
        (r.main / ".crew/why-slow/report.md").write_text("# report\n")
        self.assertEqual(r.crew("close", "why-slow")[0], 0)

    def test_bad_input_is_refused(self):
        r = Repo(); r.crew("new", "t", "--kind", "ship")
        self.assertNotEqual(r.crew("new", "../evil", "--kind", "ship")[0], 0)
        self.assertNotEqual(r.crew("new", "t", "--kind", "ship")[0], 0)
        self.assertNotEqual(r.crew("new", "u", "--kind", "other")[0], 0)
        self.assertNotEqual(r.crew("status", "t", "progress", "x")[0], 0)
        self.assertNotEqual(r.crew("status", "nope", "working", "x")[0], 0)
        self.assertNotEqual(r.crew("set", "t", "closed=yes")[0], 0)

    def test_session_start_lists_open_tasks_from_a_worktree(self):
        r = Repo()
        (r.wt / ".agents/scripts").mkdir(parents=True)
        (r.wt / ".agents/scripts/crew.py").write_text(CREW.read_text())
        r.crew("new", "t", "--kind", "ship"); r.crew("status", "t", "needs-decision", "which db?")
        p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps({"cwd": str(r.wt)}), capture_output=True, text=True)
        ctx = json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("- t (ship): needs-decision which db?", ctx)
        self.assertIn("Recovery", ctx)


if __name__ == "__main__":
    unittest.main()
