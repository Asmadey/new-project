"""Tests for the QA runner (.agents/skills/qa/scripts/qa_run.py) and the /menu listing.
Run: python3 -m unittest tests/test_qa.py -v
No browser, model or network: the browser agent is replaced by a scripted fake."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import contextlib, importlib.util, io, json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "template"
spec = importlib.util.spec_from_file_location("qa_run", TPL / ".agents/skills/qa/scripts/qa_run.py")
qa = importlib.util.module_from_spec(spec); spec.loader.exec_module(qa)


def agent(states, fail=None):
    """An Agent class whose run() yields the scripted states."""
    class Fake:
        opened = []
        def __init__(self, url, goals):
            Fake.opened.append((url, goals))
            if fail:
                raise fail
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def run(self): yield from states
    return Fake


def state(status, url="http://localhost:3000/dashboard", text="Welcome back", title="App", actions=1):
    return {"status": status, "page": {"url": url, "title": title, "text": text},
            "history": [{"action": "CLICK", "kind": "button", "text": None, "page_changed": True}] * actions}


def project(scenarios=None, base="http://localhost:3000"):
    d = Path(tempfile.mkdtemp()).resolve()
    if scenarios is not None:
        (d / "qa").mkdir(); (d / "qa/scenarios.json").write_text(json.dumps({"base_url": base, "scenarios": scenarios}))
    return d


def run(argv, factory, d):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = qa.main(argv, agent_factory=factory, project=d)
    return code, out.getvalue()


SIGNUP = {"name": "signup", "path": "/", "goals": ["Open sign-up", "Create account"],
          "expect": {"url_path": "/dashboard", "text_contains": ["Welcome"], "text_absent": ["Error"]}}


class Verdicts(unittest.TestCase):
    def test_done_with_expectations_met_passes_and_leaves_a_trace(self):
        d = project([SIGNUP]); fake = agent([state("ready"), state("done")])
        code, out = run([], fake, d)
        self.assertEqual(code, 0, out)
        self.assertIn("QA_SCENARIO name=signup status=PASS", out); self.assertIn("QA_PASSED scenarios=1", out)
        self.assertEqual(fake.opened, [("http://localhost:3000/", ["Open sign-up", "Create account"])])
        trace = json.loads((d / "logs/qa/signup.json").read_text())
        self.assertEqual((trace["status"], trace["page"]["url"]), ("PASS", "http://localhost:3000/dashboard"))

    def test_the_agents_done_is_not_believed_when_the_page_disagrees(self):
        for final, expected_reason in (
            (state("done", url="http://localhost:3000/login"), "path is '/login'"),
            (state("done", text="Welcome. Error: card declined"), "forbidden text 'Error'"),
            (state("done", text="Nothing here"), "lacks text 'Welcome'"),
        ):
            code, out = run([], agent([final]), project([SIGNUP]))
            self.assertEqual(code, 1, out); self.assertIn("status=FAIL", out); self.assertIn(expected_reason, out)
            self.assertIn("QA_FAILED passed=0 failed=1", out)

    def test_a_scenario_without_expectations_cannot_pass(self):
        code, out = run([], agent([state("done")]), project([{**SIGNUP, "expect": {}}]))
        self.assertEqual(code, 1, out); self.assertIn("status=UNVERIFIED", out)

    def test_blocked_agent_runaway_and_crash_are_blocked_not_passed(self):
        cases = ((agent([state("blocked")]), "blocked"),
                 (agent([state("ready", actions=n) for n in range(1, 60)]), "after 40 actions"),
                 (agent([], fail=RuntimeError("Chrome is not reachable")), "RuntimeError: Chrome is not reachable"))
        for fake, reason in cases:
            code, out = run([], fake, project([SIGNUP]))
            self.assertEqual(code, 1, out); self.assertIn("status=BLOCKED", out); self.assertIn(reason, out)

    def test_one_failing_scenario_fails_the_run_but_all_are_reported(self):
        d = project([SIGNUP, {**SIGNUP, "name": "second", "expect": {"text_contains": ["Never shown"]}}])
        code, out = run([], agent([state("done")]), d)
        self.assertEqual(code, 1, out)
        self.assertIn("name=signup status=PASS", out); self.assertIn("name=second status=FAIL", out)
        self.assertIn("QA_FAILED passed=1 failed=1", out)
        code, out = run(["--only", "signup"], agent([state("done")]), d)
        self.assertEqual(code, 0, out)


class Hosts(unittest.TestCase):
    def test_only_local_hosts_unless_the_human_names_one(self):
        fake = agent([state("done", url="https://staging.example.com/dashboard")])
        d = project([SIGNUP], base="https://staging.example.com")
        code, out = run([], fake, d)
        self.assertEqual(code, 3, out); self.assertIn("QA_ERROR host not allowed: staging.example.com", out)
        self.assertEqual(fake.opened, [])
        code, out = run(["--allow-host", "staging.example.com"], fake, d)
        self.assertEqual(code, 0, out)

    def test_lookalike_hosts_are_not_local(self):
        for url in ("http://localhost.evil.com/", "http://evil.com/?localhost", "http://127.0.0.1.evil.com/", "http://app.test.evil.com/"):
            self.assertFalse(qa.allowed_host(url), url)
        for url in ("http://localhost:3000/x", "http://127.0.0.1:8000", "http://app.localhost/", "https://shop.test/cart"):
            self.assertTrue(qa.allowed_host(url), url)

    def test_leaving_the_allowed_hosts_stops_the_scenario(self):
        fake = agent([state("ready"), state("ready", url="https://accounts.google.com/signin"), state("done")])
        code, out = run([], fake, project([SIGNUP]))
        self.assertEqual(code, 1, out); self.assertIn("status=BLOCKED", out); self.assertIn("left the allowed hosts: accounts.google.com", out)


class Setup(unittest.TestCase):
    def test_missing_or_broken_scenarios_are_an_error_not_a_pass(self):
        code, out = run([], agent([state("done")]), project())
        self.assertEqual(code, 3, out); self.assertIn("QA_ERROR no scenarios file", out)
        for bad in ([], [{"name": "Bad Name", "goals": ["x"]}], [{"name": "a", "goals": []}],
                    [{"name": "a", "goals": ["x"], "expect": {"looks_good": True}}], [SIGNUP, SIGNUP]):
            code, out = run(["--check"], None, project(bad))
            self.assertEqual(code, 3, f"{bad} -> {out}")

    def test_check_counts_scenarios_without_touching_a_browser(self):
        code, out = run(["--check"], None, project([SIGNUP, {**SIGNUP, "name": "bare", "expect": {}}]))
        self.assertEqual(code, 0, out); self.assertIn("QA_CHECK_OK scenarios=2 unverified=1", out)

    def test_the_bundled_example_is_a_valid_scenarios_file(self):
        d = project(); (d / "qa").mkdir()
        (d / "qa/scenarios.json").write_text((TPL / ".agents/skills/qa/scenarios.example.json").read_text())
        code, out = run(["--check"], None, d)
        self.assertEqual(code, 0, out); self.assertIn("unverified=0", out)

    def test_adhoc_run_needs_a_goal(self):
        code, out = run(["--url", "http://localhost:3000"], agent([state("done")]), project())
        self.assertEqual(code, 3, out)
        code, out = run(["--url", "http://localhost:3000", "--goal", "Open it", "--expect-text", "Welcome"], agent([state("done")]), project())
        self.assertEqual(code, 0, out)


class OpenRouterKey(unittest.TestCase):
    def test_jev_requests_are_redirected_and_other_requests_untouched(self):
        calls = []
        def original(url, key, body):
            calls.append((url, key, body)); return {"answers": {}}
        post = qa.openrouter_redirect(original, "or-key", "typesafe/jev-1.13")
        result = post(qa.TYPESAFE_URL, "via-openrouter", {"model": "jev-latest", "state": {"x": 1}, "questions": {}})
        self.assertEqual(calls[-1], (qa.OPENROUTER_JEV_URL, "or-key", {"model": "typesafe/jev-1.13", "state": {"x": 1}, "questions": {}}))
        self.assertEqual(result["model"], "typesafe/jev-1.13")
        post("https://openrouter.ai/api/v1/chat/completions", "text-key", {"m": 1})
        self.assertEqual(calls[-1], ("https://openrouter.ai/api/v1/chat/completions", "text-key", {"m": 1}))

    def test_key_is_read_from_the_projects_dotenv(self):
        d = project(); (d / ".env").write_text('# c\nexport OPENROUTER_API_KEY="fake-key-0000"\n'); (d / "sub").mkdir()
        self.assertEqual(qa.read_dotenv_key(d / "sub", "OPENROUTER_API_KEY"), "fake-key-0000")
        self.assertEqual(qa.read_dotenv_key(d, "OTHER"), "")


class Menu(unittest.TestCase):
    def test_menu_lists_every_command_and_skill_and_the_taken_names(self):
        p = subprocess.run([sys.executable, str(TPL / ".agents/scripts/menu.py")], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        for skill in (TPL / ".agents/skills").glob("*/SKILL.md"):
            self.assertRegex(p.stdout, rf"(?m)^  /{skill.parent.name}\s+\S", skill.parent.name)
        self.assertRegex(p.stdout, r"/status\s.*/where"); self.assertRegex(p.stdout, r"/help\s.*/menu")


if __name__ == "__main__":
    unittest.main()
