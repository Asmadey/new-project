"""Tests for the context7 headersHelper (template/.agents/scripts/context7_headers.py): the key is read
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
from the project's .env as text, goes out only inside the JSON on stdout, and a missing key never fails.
Run: python3 -m unittest tests/test_context7.py -v"""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "template/.agents/scripts/context7_headers.py"
KEY = "test-not-a-real-key-0123456789"


def run(env_text=None):
    d = Path(tempfile.mkdtemp())
    if env_text is not None:
        (d / ".env").write_text(env_text)
    p = subprocess.run([sys.executable, str(SCRIPT)], cwd=d, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


class Headers(unittest.TestCase):
    def test_plain_quoted_and_exported_keys_become_a_bearer_header(self):
        for line in (f"CONTEXT7_API_KEY={KEY}", f'CONTEXT7_API_KEY="{KEY}"', f"CONTEXT7_API_KEY='{KEY}'",
                     f"export CONTEXT7_API_KEY={KEY}", f"  CONTEXT7_API_KEY = {KEY} # note"):
            code, out, err = run("OPENROUTER_API_KEY=other\n" + line + "\n")
            self.assertEqual(code, 0, line)
            self.assertEqual(json.loads(out), {"Authorization": "Bearer " + KEY}, line)
            self.assertNotIn(KEY, err, "the key must never reach stderr")

    def test_no_file_no_key_or_a_lookalike_gives_empty_headers_and_exit_zero(self):
        for env in (None, "", "OPENROUTER_API_KEY=x\n", "CONTEXT7_API_KEY=\n", f"# CONTEXT7_API_KEY={KEY}\n",
                    f"NOT_CONTEXT7_API_KEY={KEY}\n", f"CONTEXT7_API_KEY_OLD={KEY}\n"):
            code, out, err = run(env)
            self.assertEqual(code, 0, repr(env))
            self.assertEqual(json.loads(out), {}, repr(env))
            self.assertIn("CONTEXT7_API_KEY is not set", err)
            self.assertNotIn(KEY, out + err)

    def test_the_last_assignment_wins_and_the_file_is_never_executed(self):
        code, out, err = run(f"CONTEXT7_API_KEY=old\nCONTEXT7_API_KEY={KEY}\n$(touch pwned)\n")
        self.assertEqual(json.loads(out), {"Authorization": "Bearer " + KEY})


PING = SCRIPT.with_name("context7_ping.py")


def load_ping():
    import importlib.util
    spec = importlib.util.spec_from_file_location("context7_ping", PING)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


class Ping(unittest.TestCase):
    """context7_ping.py asks the server whether the key works and prints only a status word. No network here:
    the response is parsed by classify() and the request goes through an injected opener."""

    def test_status_words(self):
        ping = load_ping()
        self.assertEqual([ping.classify(s) for s in (200, 401, 403, 429, 500, None)],
                         ["OK", "INVALID_KEY", "INVALID_KEY", "HTTP_429", "HTTP_500", "NETWORK"])
        self.assertEqual([ping.classify(s) for s in (301, 302, 307, 308)], ["REDIRECT"] * 4)
        self.assertEqual(ping.classify("TLS"), "TLS")

    def test_the_request_carries_the_bearer_key_to_context7_only_and_errors_map_to_words(self):
        import urllib.error
        ping, seen = load_ping(), []

        def answer(code):
            def opener(request, timeout):
                seen.append((request.full_url, request.get_header("Authorization")))
                raise urllib.error.HTTPError(request.full_url, code, "x", {}, None)
            return opener

        self.assertEqual(ping.fetch_status(KEY, answer(401)), 401)
        self.assertEqual(seen, [(ping.URL, "Bearer " + KEY)])
        self.assertTrue(ping.URL.startswith("https://context7.com/api/v2/libs/search?"))

        def offline(request, timeout):
            raise urllib.error.URLError("no route for " + KEY)
        self.assertIsNone(ping.fetch_status(KEY, offline))

        import ssl

        def no_ca(request, timeout):
            raise urllib.error.URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate " + KEY))
        self.assertEqual(ping.fetch_status(KEY, no_ca), "TLS", "a missing CA bundle is not 'no network'")

    def test_a_redirect_is_not_followed_and_the_key_is_not_sent_to_the_new_address(self):
        """Real sockets on localhost: server A answers 302 -> server B; B must see no request at all."""
        import http.server, threading
        ping, seen_by_b = load_ping(), []

        class B(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen_by_b.append(self.headers.get("Authorization")); self.send_response(200); self.end_headers()
            log_message = lambda *a: None

        b = http.server.HTTPServer(("127.0.0.1", 0), B)

        class A(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302); self.send_header("Location", "http://127.0.0.1:%d/" % b.server_port); self.end_headers()
            log_message = lambda *a: None

        a = http.server.HTTPServer(("127.0.0.1", 0), A)
        for srv in (a, b):
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            status = ping.fetch_status(KEY, url="http://127.0.0.1:%d/" % a.server_port)
        finally:
            a.shutdown(); b.shutdown(); a.server_close(); b.server_close()
        self.assertEqual((status, ping.classify(status)), (302, "REDIRECT"))
        self.assertEqual(seen_by_b, [], "the Authorization header followed the redirect")

    def test_main_prints_one_word_exits_by_it_and_never_prints_the_key(self):
        import contextlib, io, os, urllib.error
        ping = load_ping()

        class Ok:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False

        def run(env_text, opener):
            d = Path(tempfile.mkdtemp())
            if env_text is not None:
                (d / ".env").write_text(env_text)
            old, out = os.getcwd(), io.StringIO()
            os.chdir(d)
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    code = ping.main(opener)
            finally:
                os.chdir(old)
            return code, out.getvalue()

        def invalid(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 401, KEY, {}, None)

        def offline(request, timeout):
            raise urllib.error.URLError(KEY)

        def never(request, timeout):
            raise AssertionError("no key, no request")

        env = "CONTEXT7_API_KEY=%s\n" % KEY
        self.assertEqual(run(env, lambda r, timeout: Ok()), (0, "CONTEXT7_PING OK\n"))
        self.assertEqual(run(env, invalid), (1, "CONTEXT7_PING INVALID_KEY\n"))
        self.assertEqual(run(env, offline), (1, "CONTEXT7_PING NETWORK\n"))
        self.assertEqual(run("OTHER=1\n", never), (1, "CONTEXT7_PING NO_KEY\n"))
        self.assertEqual(run(None, never), (1, "CONTEXT7_PING NO_KEY\n"))

    def test_stack_check_sends_a_rejected_key_through_the_ping_and_names_the_reconnect(self):
        text = (PING.parents[1] / "skills/stack-check/SKILL.md").read_text(encoding="utf-8")
        for needle in ("context7_ping.py", "INVALID_KEY", "REDIRECT", "/mcp", "новую сессию"):
            self.assertIn(needle, text)
        self.assertTrue(PING.exists())


if __name__ == "__main__":
    unittest.main()
