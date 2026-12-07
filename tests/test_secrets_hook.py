"""Tests for the secrets hook (template/.agents/hooks/pre_tool_use_secrets.py) and env_check.py.
This hook does not cover the project's own .env (the Read deny in settings.json and the rules do); machine credentials and rm -rf stay
blocked. env_check.py remains the by-name check that never prints a value.
Run: python3 -m unittest tests/test_secrets_hook.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, re, subprocess, sys, tempfile, unittest
from pathlib import Path

TPL = Path(__file__).resolve().parent.parent / "template" / ".agents"
KEY = "test-not-a-real-key-0123456789"


def bash(command):
    p = subprocess.run([sys.executable, str(TPL / "hooks" / "pre_tool_use_secrets.py")],
                       input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}}),
                       capture_output=True, text=True)
    return p.returncode, p.stderr


class Guard(unittest.TestCase):
    def test_the_projects_own_env_file_may_be_read(self):
        for cmd in ("cat .env", "grep KEY .env", "head -1 ./config/.env.production", "cat .env.example", "env | sort",
                    "python3 .agents/scripts/env_check.py CONTEXT7_API_KEY"):
            self.assertEqual(bash(cmd)[0], 0, cmd)

    def test_machine_credentials_stay_blocked(self):
        for cmd in ("cat ~/.ssh/id_ed25519", "cat ~/.aws/credentials", "cat server.pem", 'cat "id_""rsa"', "cat ~/.netrc"):
            self.assertEqual(bash(cmd)[0], 2, cmd)

    def test_recursive_force_delete_stays_blocked(self):
        self.assertEqual(bash("rm -rf build")[0], 2)
        self.assertEqual(bash("rm build/a.txt")[0], 0)


def check(env_text, *names):
    d = Path(tempfile.mkdtemp())
    if env_text is not None:
        (d / ".env").write_text(env_text)
    p = subprocess.run([sys.executable, str(TPL / "scripts" / "env_check.py"), *names], cwd=d, capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


class EnvCheck(unittest.TestCase):
    def test_reports_ok_empty_missing_by_name_and_never_prints_a_value(self):
        env = f"CONTEXT7_API_KEY={KEY}\nEMPTY_ONE=\nexport QUOTED='{KEY}'\n# COMMENTED={KEY}\nOLD_API_KEY_X={KEY}\n"
        code, out, err = check(env, "CONTEXT7_API_KEY", "EMPTY_ONE", "QUOTED", "COMMENTED", "OLD_API_KEY")
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines(), ["CONTEXT7_API_KEY: OK", "EMPTY_ONE: EMPTY", "QUOTED: OK",
                                            "COMMENTED: MISSING", "OLD_API_KEY: MISSING"])
        self.assertNotIn(KEY, out + err)

    def test_exit_zero_only_when_every_name_is_ok_and_a_missing_file_is_missing(self):
        self.assertEqual(check(f"A={KEY}\nB={KEY}\n", "A", "B")[0], 0)
        code, out, _ = check(None, "A")
        self.assertEqual((code, out), (1, "A: MISSING\n"))

    def test_shape_tells_a_wrong_paste_from_a_rejected_key_without_the_value(self):
        good = "ctx7sk-" + "a" * 36
        code, out, err = check(f"CONTEXT7_API_KEY={good}\n", "--shape", "CONTEXT7_API_KEY")
        self.assertEqual((code, out), (0, "CONTEXT7_API_KEY: OK (SHAPE prefix=yes length=43 whitespace=no)\n"))
        code, out, err = check("CONTEXT7_API_KEY=sk-wrong key\n", "--shape", "CONTEXT7_API_KEY")
        self.assertEqual(out, "CONTEXT7_API_KEY: OK (SHAPE prefix=no length=12 whitespace=yes)\n")
        self.assertNotIn("wrong", out + err)
        # the prefix is not an argument, so it cannot be used to probe a value
        self.assertEqual(check(f"X={good}\n", "--shape", "ctx7sk", "X")[0], 1)
        self.assertEqual(check(f"X={good}\n", "--shape", "X")[1], "X: OK\n")

    def test_only_names_are_accepted(self):
        for args in ((), ("A=1",), ("$(id)",), ("two words",)):
            self.assertEqual(check(f"A={KEY}\n", *args)[0], 2, args)


class Docs(unittest.TestCase):
    ROOT = TPL.parent

    def test_every_script_the_instructions_name_exists(self):
        import re
        texts = [self.ROOT / "AGENTS.md", *(TPL / "skills").glob("*/SKILL.md"),
                 *(TPL / "rules").glob("*.md")]
        for f in texts:
            for script in set(re.findall(r"\.agents/scripts/([A-Za-z0-9_]+\.py)", f.read_text(encoding="utf-8"))):
                self.assertTrue((TPL / "scripts" / script).exists(), "%s names a missing script %s" % (f.name, script))

    def test_stack_check_walks_a_rejected_key_through_the_runnable_shape_check(self):
        text = (TPL / "skills" / "stack-check" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("Invalid API key", text)
        command = re.search(r"`python3 \.agents/scripts/(env_check\.py --shape [A-Z0-9_]+)`", text)
        self.assertTrue(command, "stack-check must give the by-name shape command")
        d = Path(tempfile.mkdtemp())
        (d / ".env").write_text("CONTEXT7_API_KEY=" + "ctx7sk-" + "b" * 36 + "\n")
        p = subprocess.run([sys.executable, str(TPL / "scripts" / command.group(1).split()[0]), *command.group(1).split()[1:]], cwd=d, capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (0, "CONTEXT7_API_KEY: OK (SHAPE prefix=yes length=43 whitespace=no)\n"))


if __name__ == "__main__":
    unittest.main()
