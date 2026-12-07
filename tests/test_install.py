"""Tests for install.sh: the one-command installer (CLI) and the agent prompt/skill.
Run: python3 -m unittest tests/test_install.py -v
Every test works on a throwaway copy of the base with a throwaway $HOME; the real
template/.env, ~/.local/bin and ~/.claude are never touched."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, os, shutil, stat, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = shutil.ignore_patterns(".git", ".env", "__pycache__", ".DS_Store", "node_modules", "worktrees", "integrations")


class Sandbox:
    def __init__(self, key=None, context7=None):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.home = self.tmp / "home"
        self.base = self.tmp / "base"
        (self.home / ".claude").mkdir(parents=True)
        shutil.copytree(ROOT, self.base, ignore=SKIP, symlinks=True)
        lines = ([f"OPENROUTER_API_KEY={key}"] if key else []) + ([f"CONTEXT7_API_KEY={context7}"] if context7 else [])
        if lines:
            (self.base / "template" / ".env").write_text("\n".join(lines) + "\n")

    def env(self, **extra):
        e = {k: v for k, v in os.environ.items() if not k.startswith(("NEW_PROJECT_", "CLAUDE_CONFIG"))}
        e.update(HOME=str(self.home), NEW_PROJECT_NO_UPDATE="1", NEW_PROJECT_NO_GRAFT="1", NEW_PROJECT_NO_LAVISH="1",
                 NEW_PROJECT_NO_EXTERNALS="1", **extra)
        return e

    def run(self, *args, cwd=None, **extra):
        cwd = cwd or self.target()
        p = subprocess.run(["bash", str(self.base / "install.sh"), *args], cwd=cwd, env=self.env(**extra), capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def target(self, name="proj"):
        d = self.tmp / name
        d.mkdir(exist_ok=True)
        return d


class Install(unittest.TestCase):
    def test_installs_into_current_folder(self):
        s = Sandbox(); d = s.target()
        code, out = s.run(cwd=d)
        self.assertEqual(code, 0, out)
        for f in ("AGENTS.md", "ARCHITECTURE.md", ".claude/settings.json", ".agents/skills/manager/SKILL.md", "harness/ci.py", "harness/stacks.json", ".github/workflows/gate.yml", "DESIGN.md", ".gitignore"):
            self.assertTrue((d / f).is_file(), f)
        self.assertTrue((d / ".git").is_dir())
        self.assertFalse(list(d.rglob("__pycache__")))

    FAKE_KEY = "test-not-a-real-key-0123456789"

    def test_context7_is_added_to_mcp_json_and_the_key_comes_from_the_project_env(self):
        s = Sandbox(); d = s.target()
        code, out = s.run()
        self.assertEqual(code, 0, out)
        server = json.loads((d / ".mcp.json").read_text())["mcpServers"]["context7"]
        self.assertEqual(server["url"], "https://mcp.context7.com/mcp")
        self.assertEqual(server["headersHelper"], "python3 .agents/scripts/context7_headers.py")
        self.assertNotIn("headers", server)
        self.assertTrue((d / ".agents/scripts/context7_headers.py").is_file())
        self.assertIn("CONTEXT7_OK", out); self.assertIn("CONTEXT7_KEY_MISSING", out)
        s2 = Sandbox(context7=self.FAKE_KEY); d2 = s2.target()
        code, out = s2.run()
        self.assertEqual(code, 0, out)
        self.assertIn("CONTEXT7_KEY_OK", out); self.assertNotIn("CONTEXT7_KEY_MISSING", out)
        self.assertNotIn(self.FAKE_KEY, out, "the key value must never be printed")
        self.assertNotIn(self.FAKE_KEY, (d2 / ".mcp.json").read_text(), "the key value must never be written to .mcp.json")
        self.assertIn(self.FAKE_KEY, (d2 / ".env").read_text())
        self.assertEqual(stat.S_IMODE((d2 / ".env").stat().st_mode), 0o600)

    def test_context7_replaces_the_earlier_base_entry_but_not_a_foreign_one(self):
        s = Sandbox(); d = s.target()
        old = {"type": "http", "url": "https://mcp.context7.com/mcp", "headers": {"Authorization": "Bearer ${CONTEXT7_API_KEY}"}}
        (d / ".mcp.json").write_text(json.dumps({"mcpServers": {"context7": old}}))
        code, out = s.run()
        self.assertEqual(code, 0, out); self.assertIn("обновлена", out)
        self.assertIn("headersHelper", json.loads((d / ".mcp.json").read_text())["mcpServers"]["context7"])
        d2 = s.target("proj2"); mine = {"command": "my-own-context7"}
        (d2 / ".mcp.json").write_text(json.dumps({"mcpServers": {"context7": mine}}))
        code, out = s.run(cwd=d2)
        self.assertEqual(code, 0, out); self.assertIn("CONTEXT7_SKIPPED", out)
        self.assertEqual(json.loads((d2 / ".mcp.json").read_text())["mcpServers"]["context7"], mine)

    def test_context7_keeps_other_servers_and_a_second_run_changes_nothing(self):
        s = Sandbox(); d = s.target()
        (d / ".mcp.json").write_text(json.dumps({"mcpServers": {"graft": {"command": "graft", "args": ["mcp"]}}}))
        self.assertEqual(s.run()[0], 0)
        first = (d / ".mcp.json").read_text()
        cfg = json.loads(first)
        self.assertEqual(sorted(cfg["mcpServers"]), ["context7", "graft", "yt-ai-kb"])
        self.assertEqual(cfg["mcpServers"]["graft"], {"command": "graft", "args": ["mcp"]})
        code, out = s.run()
        self.assertEqual(code, 0, out); self.assertIn("уже есть", out)
        self.assertEqual((d / ".mcp.json").read_text(), first)

    def test_context7_leaves_a_broken_mcp_json_alone_and_can_be_declined(self):
        s = Sandbox(); d = s.target()
        (d / ".mcp.json").write_text("{not json")
        code, out = s.run()
        self.assertEqual(code, 0, out); self.assertIn("CONTEXT7_SKIPPED", out)
        self.assertEqual((d / ".mcp.json").read_text(), "{not json")
        d2 = s.target("proj2")
        self.assertEqual(s.run(cwd=d2, NEW_PROJECT_NO_CONTEXT7="1", NEW_PROJECT_NO_YTKB="1")[0], 0)
        self.assertFalse((d2 / ".mcp.json").exists())

    def test_target_argument_and_test_command(self):
        s = Sandbox(); d = s.tmp / "made" / "here"
        code, out = s.run(str(d), "python -m pytest -q", cwd=s.tmp)
        self.assertEqual(code, 0, out)
        self.assertIn('TEST_COMMAND = "python -m pytest -q"', (d / ".agents/hooks/stop_tests_must_pass.py").read_text())
        self.assertFalse((s.tmp / "AGENTS.md").exists())

    def test_existing_files_are_kept(self):
        s = Sandbox(); d = s.target()
        (d / "AGENTS.md").write_text("mine\n")
        code, out = s.run(cwd=d)
        self.assertEqual(code, 0, out)
        self.assertEqual((d / "AGENTS.md").read_text(), "mine\n")
        self.assertTrue((d / "harness/ci.py").is_file())

    def test_refuses_home_and_the_base_itself(self):
        s = Sandbox()
        for bad in (s.home, s.base, s.base / "template"):
            code, out = s.run(cwd=bad)
            self.assertNotEqual(code, 0, out)
        self.assertFalse((s.home / "AGENTS.md").exists())
        self.assertFalse((s.base / "AGENTS.md").exists())

    def test_key_is_copied_private_and_never_printed(self):
        s = Sandbox(key="fake-key-for-tests-0000"); d = s.target()
        code, out = s.run(cwd=d)
        self.assertEqual(code, 0, out)
        self.assertEqual(stat.S_IMODE((d / ".env").stat().st_mode), 0o600)
        self.assertIn("KEY_OK", out)
        self.assertNotIn("fake-key-for-tests", out)

    def test_missing_key_is_reported_loudly(self):
        s = Sandbox(); d = s.target()
        code, out = s.run(cwd=d)
        self.assertEqual(code, 0, out)
        self.assertFalse((d / ".env").exists())
        self.assertIn("KEY_MISSING", out)
        self.assertIn(str(s.base / "template" / ".env"), out)


class Machine(unittest.TestCase):
    def test_setup_links_command_and_writes_skill_only(self):
        s = Sandbox(); d = s.target()
        code, out = s.run("--setup", cwd=d)
        self.assertEqual(code, 0, out)
        link = s.home / ".local/bin/new-project"
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), s.base / "install.sh")
        skill = (s.home / ".agents/skills/new-project/SKILL.md").read_text()
        self.assertTrue(skill.startswith("---\nname: new-project\n"))
        self.assertIn((s.base / "agent" / "PROMPT.md").read_text().strip(), skill)
        self.assertEqual(list(d.iterdir()), [])

    def test_command_works_through_the_symlink(self):
        s = Sandbox(); d = s.target()
        s.run("--setup", cwd=d)
        p = subprocess.run([str(s.home / ".local/bin/new-project")], cwd=d, env=s.env(), capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue((d / "AGENTS.md").is_file())

    def test_foreign_skill_is_not_overwritten(self):
        s = Sandbox()
        f = s.home / ".agents/skills/new-project/SKILL.md"
        f.parent.mkdir(parents=True); f.write_text("someone else's skill\n")
        code, out = s.run("--setup")
        self.assertEqual(code, 0, out)
        self.assertEqual(f.read_text(), "someone else's skill\n")
        self.assertIn("SKILL_SKIPPED", out)

    def test_no_claude_dir_means_no_skill(self):
        s = Sandbox(); shutil.rmtree(s.home / ".claude")
        code, out = s.run("--setup")
        self.assertEqual(code, 0, out)
        self.assertFalse((s.home / ".claude").exists())

    def test_guard_is_installed_and_registered_once_keeping_other_settings(self):
        s = Sandbox()
        settings = s.home / ".claude/settings.json"
        settings.write_text(json.dumps({"statusLine": {"command": "mine"}, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "keep"}]}]}}))
        for _ in range(2):
            code, out = s.run("--setup")
            self.assertEqual(code, 0, out)
        guard = s.home / ".agents/hooks/deny-dangerous.sh"
        self.assertTrue(os.access(guard, os.X_OK))
        data = json.loads(settings.read_text())
        self.assertEqual(data["statusLine"], {"command": "mine"})
        self.assertEqual(data["hooks"]["Stop"][0]["hooks"][0]["command"], "keep")
        mine = [h for g in data["hooks"]["PreToolUse"] for h in g["hooks"] if "deny-dangerous.sh" in h["command"]]
        self.assertEqual(len(mine), 1, data["hooks"]["PreToolUse"])
        self.assertEqual(json.loads((s.home / ".claude/settings.json.new-project.bak").read_text())["statusLine"], {"command": "mine"})
        # the registered command is the real thing: it blocks and allows through the hook protocol
        run = lambda cmd: subprocess.run(mine[0]["command"], shell=True, input=json.dumps({"tool_input": {"command": cmd}}),
                                         capture_output=True, text=True, env=s.env()).returncode
        self.assertEqual(run("rm -rf ~"), 2)
        self.assertEqual(run("rm -rf node_modules"), 0)

    def test_broken_global_settings_are_left_alone(self):
        s = Sandbox()
        settings = s.home / ".claude/settings.json"; settings.write_text("{ not json")
        code, out = s.run("--setup")
        self.assertEqual(code, 0, out); self.assertIn("GUARD_SKIPPED", out)
        self.assertEqual(settings.read_text(), "{ not json")

    def test_guard_can_be_declined(self):
        s = Sandbox()
        code, out = s.run("--setup", NEW_PROJECT_NO_GUARD="1")
        self.assertEqual(code, 0, out)
        self.assertFalse((s.home / ".agents/hooks").exists())
        self.assertFalse((s.home / ".claude/settings.json").exists())

    def test_project_gets_the_mods_and_global_settings_stay_untouched(self):
        s = Sandbox(); d = s.target()
        code, out = s.run(cwd=d, NEW_PROJECT_NO_GUARD="1")
        self.assertEqual(code, 0, out)
        for mod in ("session-band", "assumptions"):
            manifest = d / ".agents/skills" / mod / ".claude-plugin/plugin.json"
            self.assertEqual(json.loads(manifest.read_text())["name"], mod)
            self.assertTrue((d / ".agents/skills" / mod / "hooks/hooks.json").is_file())
        self.assertFalse((s.home / ".claude/settings.json").exists())

    def test_unknown_tool_set_fails(self):
        s = Sandbox()
        code, out = s.run("--tools", "nope")
        self.assertNotEqual(code, 0, out)

    def test_prompt_prints_the_agent_prompt(self):
        s = Sandbox(); d = s.target()
        code, out = s.run("--prompt", cwd=d)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip(), (s.base / "agent" / "PROMPT.md").read_text().strip())
        self.assertEqual(list(d.iterdir()), [])

    def test_unknown_flag_fails(self):
        s = Sandbox()
        code, out = s.run("--nope")
        self.assertNotEqual(code, 0)


class Remote(unittest.TestCase):
    """`gh api .../install.sh | bash`: the script arrives on stdin with no checkout around it."""

    def origin(self, s):
        o = s.tmp / "origin"
        shutil.copytree(s.base, o, symlinks=True)
        git = lambda *a: subprocess.run(["git", "-C", str(o), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
        git("init", "-q", "-b", "main"); git("add", "-A"); git("commit", "-q", "-m", "base")
        return o

    def piped(self, s, cwd, **extra):
        script = (s.base / "install.sh").read_text()
        e = s.env(**extra); e.pop("NEW_PROJECT_NO_UPDATE")
        p = subprocess.run([shutil.which("bash")], input=script, cwd=cwd, env=e, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_piped_script_clones_then_installs_here(self):
        s = Sandbox(); o = self.origin(s); d = s.target()
        code, out = self.piped(s, d, NEW_PROJECT_REPO=str(o))
        self.assertEqual(code, 0, out)
        self.assertTrue((s.home / ".new-project/template/AGENTS.md").is_file())
        self.assertTrue((d / "AGENTS.md").is_file())
        self.assertEqual((s.home / ".local/bin/new-project").resolve(), s.home / ".new-project/install.sh")

    def no_gh_path(self, s, fake_gh=None):
        """PATH without gh: git and python3 through a shim dir, every directory holding gh dropped.
        fake_gh: text of a stand-in gh script (an installed gh that is not logged in)."""
        shim = s.tmp / "shim"; shim.mkdir()
        if fake_gh is not None:
            (shim / "gh").write_text("#!/bin/sh\n" + fake_gh); (shim / "gh").chmod(0o755)
        dirs = [str(shim)]
        for i, d in enumerate(p for p in os.environ["PATH"].split(os.pathsep) if p):
            if not (Path(d) / "gh").exists():
                dirs.append(d); continue
            # gh shares the folder with bash and coreutils (/usr/bin on Linux): mirror it without gh.
            mirror = s.tmp / ("nogh%d" % i); mirror.mkdir()
            for entry in Path(d).iterdir():
                if entry.name != "gh" and not (mirror / entry.name).exists():
                    (mirror / entry.name).symlink_to(entry)
            dirs.append(str(mirror))
        return os.pathsep.join(dirs)

    def test_owner_repo_without_gh_falls_back_to_plain_git_clone(self):
        s = Sandbox(); o = self.origin(s); d = s.target()
        hub = s.tmp / "hub"; (hub / "Owner").mkdir(parents=True)
        subprocess.run(["git", "clone", "-q", "--bare", str(o), str(hub / "Owner/base.git")], check=True)
        code, out = self.piped(s, d, NEW_PROJECT_REPO="Owner/base", NEW_PROJECT_GIT_BASE=hub.as_uri(), PATH=self.no_gh_path(s))
        self.assertEqual(code, 0, out)
        self.assertIn("Клонирую Owner/base", out)
        self.assertTrue((d / "AGENTS.md").is_file())

    def test_gh_that_is_not_logged_in_is_not_used(self):
        s = Sandbox(); o = self.origin(s); d = s.target()
        hub = s.tmp / "hub"; (hub / "Owner").mkdir(parents=True)
        subprocess.run(["git", "clone", "-q", "--bare", str(o), str(hub / "Owner/base.git")], check=True)
        path = self.no_gh_path(s, fake_gh='[ "$1 $2" = "auth status" ] && exit 1\necho "gh must not clone" >&2; exit 3\n')
        code, out = self.piped(s, d, NEW_PROJECT_REPO="Owner/base", NEW_PROJECT_GIT_BASE=hub.as_uri(), PATH=path)
        self.assertEqual(code, 0, out)
        self.assertNotIn("gh must not clone", out)
        self.assertTrue((d / "AGENTS.md").is_file())

    def test_default_repo_is_the_public_one(self):
        text = (ROOT / "install.sh").read_text(encoding="utf-8")
        self.assertIn('NEW_PROJECT_REPO:-Asmadey/new-project}', text)
        self.assertIn("${NEW_PROJECT_GIT_BASE:-https://github.com}/$repo.git", text)

    def test_second_run_picks_up_new_commits(self):
        s = Sandbox(); o = self.origin(s)
        self.piped(s, s.target("one"), NEW_PROJECT_REPO=str(o))
        (o / "template" / "FRESH.md").write_text("new\n")
        subprocess.run(["git", "-C", str(o), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(o), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "more"], check=True)
        d = s.target("two")
        e = s.env(); e.pop("NEW_PROJECT_NO_UPDATE")
        p = subprocess.run([str(s.home / ".local/bin/new-project")], cwd=d, env=e, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertTrue((d / "FRESH.md").is_file())


if __name__ == "__main__":
    unittest.main()
