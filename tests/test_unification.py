"""One layout for every agent: content in .agents/, AGENTS.md as the only rules file, commands as skills,
the yt-ai-kb MCP server, session traces, and the move of a project installed from the old layout.
Run: python3 -m unittest tests/test_unification.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "template"
KEY = "test-not-a-real-key-0123456789"


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)


class Layout(unittest.TestCase):
    def test_claude_and_bb_folders_hold_only_links_and_settings(self):
        self.assertEqual(sorted(p.name for p in (TPL / ".claude").iterdir()), ["agents", "settings.json", "skills"])
        self.assertEqual(os.readlink(TPL / ".claude/skills"), "../.agents/skills")
        self.assertEqual(os.readlink(TPL / ".claude/agents"), "../.agents/agents")
        self.assertEqual(os.readlink(TPL / ".bb/skills"), "../.agents/skills")
        self.assertEqual(os.readlink(TPL / ".bb/AGENTS.md"), "../AGENTS.md")
        self.assertFalse((TPL / "CLAUDE.md").exists())

    def test_every_quick_command_is_a_skill_any_agent_can_load(self):
        menu = (TPL / ".agents/scripts/menu.py").read_text()
        for name in ("qa", "gate", "ship", "next", "cases", "menu"):
            self.assertIn('"%s"' % name, menu)
            skill = (TPL / ".claude/skills" / name / "SKILL.md").read_text()  # through the link Claude Code reads
            self.assertTrue(skill.startswith("---\nname: %s\n" % name), name)
            self.assertNotIn("$ARGUMENTS", skill, "%s: only Claude Code substitutes it" % name)
            self.assertEqual(os.readlink(TPL / ".agents/commands" / (name + ".md")), "../skills/%s/SKILL.md" % name)
            self.assertFalse((TPL / ".agents/skills" / name / "SKILL.md").is_symlink(), "Codex skips a SKILL.md that is a link")
        listed = set(re.findall(r'"([\w-]+)"', re.search(r"^COMMANDS = \[(.*)\]$", menu, re.M).group(1)))
        self.assertEqual({p.stem for p in (TPL / ".agents/commands").iterdir()}, listed)

    def test_architecture_template_names_the_default_stack_and_the_split(self):
        text = (TPL / "ARCHITECTURE.md").read_text()
        for needle in ("TypeScript, Rust или Go", "FastAPI", "Postgres через Supabase", "Supabase Auth",
                       "## Фронтенд", "## Бэкенд", "## Облако и локальная среда", "## Версии стека"):
            self.assertIn(needle, text)


class Install(unittest.TestCase):
    def run_install(self, env_text=""):
        tmp = Path(tempfile.mkdtemp()).resolve()
        base, home, d = tmp / "base", tmp / "home", tmp / "proj"
        shutil.copytree(ROOT, base, symlinks=True, ignore=shutil.ignore_patterns(".git", "worktrees", "integrations", "node_modules", "__pycache__", ".env"))
        (home / ".claude").mkdir(parents=True); d.mkdir()
        if env_text:
            (base / "template/.env").write_text(env_text)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("NEW_PROJECT_", "CLAUDE_CONFIG", "AGENTS_HOME"))}
        env.update(HOME=str(home), NEW_PROJECT_NO_UPDATE="1", NEW_PROJECT_NO_GRAFT="1", NEW_PROJECT_NO_LAVISH="1", NEW_PROJECT_NO_EXTERNALS="1")
        p = subprocess.run(["bash", str(base / "install.sh")], cwd=d, env=env, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr, d, home

    def test_project_gets_the_kb_server_without_the_key_and_no_claude_md(self):
        code, out, d, home = self.run_install("YT_AI_KB_API_KEY=%s\n" % KEY)
        self.assertEqual(code, 0, out)
        server = json.loads((d / ".mcp.json").read_text())["mcpServers"]["yt-ai-kb"]
        self.assertEqual(server["url"], "https://piramiza.com/mcp/yt-ai-kb")
        self.assertNotIn(KEY, (d / ".mcp.json").read_text())
        self.assertIn("YTKB_KEY_OK", out)
        p = subprocess.run(server["headersHelper"].split(), cwd=d, capture_output=True, text=True)
        self.assertEqual(json.loads(p.stdout), {"Authorization": "Bearer " + KEY})
        self.assertFalse((d / "CLAUDE.md").exists())
        self.assertTrue((d / ".claude/skills").is_symlink())
        self.assertTrue((d / ".claude/skills/qa/SKILL.md").is_file())
        self.assertTrue(os.access(d / ".agents/scripts/lavish", os.X_OK))

    def test_the_global_skill_lives_in_agents_home_and_claude_gets_a_link(self):
        code, out, d, home = self.run_install()
        self.assertEqual(code, 0, out)
        self.assertIn("YTKB_KEY_MISSING", out)
        self.assertTrue((home / ".agents/skills/new-project/SKILL.md").is_file())
        link = home / ".claude/skills/new-project"
        self.assertTrue(link.is_symlink())
        self.assertEqual(link.resolve(), (home / ".agents/skills/new-project").resolve())


class Headers(unittest.TestCase):
    def test_only_a_variable_name_is_accepted_and_no_key_means_no_header(self):
        d = Path(tempfile.mkdtemp())
        script = [sys.executable, str(TPL / ".agents/scripts/mcp_headers.py")]
        self.assertEqual(subprocess.run(script + ["../x"], cwd=d, capture_output=True).returncode, 2)
        p = subprocess.run(script + ["YT_AI_KB_API_KEY"], cwd=d, capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout.strip()), (0, "{}"))


def transcript(path):
    """Two human turns: the first with a failed command and a call that never got a result."""
    rows = [
        {"type": "custom-title", "customTitle": "Fix login"},
        {"type": "user", "timestamp": "2026-11-17T10:00:00.000Z", "cwd": "/w", "gitBranch": "main",
         "message": {"role": "user", "content": "> old quote\nfix the login " + KEY}},
        {"type": "assistant", "timestamp": "2026-11-17T10:00:05.000Z",
         "message": {"id": "m1", "model": "claude-x", "usage": {"input_tokens": 10, "output_tokens": 4}, "content": [
             {"type": "text", "text": "Looking."},
             {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "false"}},
             {"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": "a.py"}}]}},
        {"type": "user", "timestamp": "2026-11-17T10:00:07.000Z",
         "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "Exit code 1\nboom"}]}},
        {"type": "assistant", "timestamp": "2026-11-17T10:00:09.000Z",
         "message": {"id": "m2", "model": "claude-x", "usage": {"input_tokens": 20, "output_tokens": 6}, "content": [{"type": "text", "text": "Done."}]}},
        {"type": "user", "timestamp": "2026-11-17T10:01:00.000Z", "message": {"role": "user", "content": "now the logout"}},
        {"type": "cost-state", "totalCostUSD": 0.5},
    ]
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")


class Traces(unittest.TestCase):
    def run_hook(self, event):
        d = Path(tempfile.mkdtemp()).resolve(); (d / ".agents").mkdir()
        (d / ".env").write_text("SOME_KEY=%s\n" % KEY)
        t = d / "t.jsonl"; transcript(t)
        for ev in event:
            payload = {"hook_event_name": ev, "transcript_path": str(t), "session_id": "s1", "cwd": str(d), "reason": "exit"}
            env = dict(os.environ, CLAUDE_PROJECT_DIR=str(d))
            p = subprocess.run([sys.executable, str(TPL / ".agents/hooks/trace.py")], input=json.dumps(payload), env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, p.stderr)
        raw = (d / "traces/2026-11-17.jsonl").read_text()
        return raw, [json.loads(l) for l in raw.splitlines()]

    def test_a_turn_carries_its_actions_and_the_next_human_signal(self):
        raw, rows = self.run_hook(["UserPromptSubmit"])
        first, second = [r for r in rows if r["kind"] == "turn"]
        self.assertEqual((first["trace_id"], first["turn_index"], first["title"], first["model"]), ("s1", 0, "Fix login", "claude-x"))
        self.assertEqual(first["actions"][0], {"tool": "Bash", "args": '{"command": "false"}', "result": "Exit code 1\nboom",
                                               "ok": False, "exit_code": 1, "error": "Exit code 1\nboom"})
        self.assertEqual((first["failed_actions"], first["untracked_actions"]), (1, 1))
        self.assertEqual(first["assistant_text"], "Looking.\n\nDone.")
        self.assertEqual(first["next_user_signal"], "now the logout")
        self.assertEqual((first["end_ts"], first["duration_s"]), ("2026-11-17T10:00:09.000Z", 9.0))
        self.assertTrue(first["user_text"].startswith("fix the login"), "the quoted line is not the human's signal")
        self.assertEqual((second["end_ts"], second["duration_s"]), (None, None), "the last turn is open until Stop")
        self.assertNotIn(KEY, raw); self.assertIn("[REDACTED:SOME_KEY]", raw)

    def test_a_rerun_rewrites_the_session_instead_of_appending_and_closes_it(self):
        raw, rows = self.run_hook(["UserPromptSubmit", "Stop", "SessionEnd"])
        self.assertEqual([r["kind"] for r in rows], ["turn", "turn", "session"])
        self.assertEqual(rows[1]["end_ts"], "2026-11-17T10:01:00.000Z")
        session = rows[2]
        self.assertEqual({k: session[k] for k in ("session_id", "source", "title", "model", "end_reason", "message_count",
                                                   "tool_call_count", "input_tokens", "output_tokens", "cost_usd", "git_branch")},
                         {"session_id": "s1", "source": "claude-code", "title": "Fix login", "model": "claude-x", "end_reason": "exit",
                          "message_count": 4, "tool_call_count": 2, "input_tokens": 30, "output_tokens": 10, "cost_usd": 0.5, "git_branch": "main"})


class Migration(unittest.TestCase):
    """A project installed from the old layout is moved, not duplicated."""

    def fixture(self):
        tmp = Path(tempfile.mkdtemp()).resolve(); base, proj = tmp / "base", tmp / "proj"
        t = base / "template"
        old = {".claude/hooks/guard.py": "guard v1\n", ".claude/skills/qa/SKILL.md": "qa v1\n", ".claude/commands/gate.md": "gate v1\n",
               ".claude/settings.json": "{}\n", "AGENTS.md": "rules\n", "CLAUDE.md": "@AGENTS.md\n", "docs/architecture.md": "arch v1\n"}
        for rel, text in old.items():
            (t / rel).parent.mkdir(parents=True, exist_ok=True); (t / rel).write_text(text)
        git(base, "init", "-q"); git(base, "add", "-A"); git(base, "commit", "-q", "-m", "old layout")
        shutil.copytree(t, proj)
        (proj / "docs/architecture.md").write_text("my architecture\n")
        (proj / ".claude/commands/mine.md").write_text("my own command\n")
        (proj / "AGENTS.md").write_text("my rules\n@.claude/rules/lessons.md\nsee `.claude/commands/gate.md` and docs/architecture.md, .claude/settings.json\n")
        shutil.rmtree(t)
        new = {".agents/hooks/guard.py": "guard v2\n", ".agents/skills/qa/SKILL.md": "qa v2\n", ".agents/skills/gate/SKILL.md": "gate v2\n",
               ".claude/settings.json": '{"v": 2}\n', "AGENTS.md": "rules\n", "ARCHITECTURE.md": "template\n"}
        for rel, text in new.items():
            (t / rel).parent.mkdir(parents=True, exist_ok=True); (t / rel).write_text(text)
        os.symlink("../.agents/skills", t / ".claude/skills")
        (t / ".agents/commands").mkdir(); os.symlink("../skills/gate/SKILL.md", t / ".agents/commands/gate.md")
        git(base, "add", "-A"); git(base, "commit", "-q", "-m", "new layout")
        return base, proj

    def upgrade(self, base, proj, *flags):
        p = subprocess.run([sys.executable, str(ROOT / "upgrade.py"), str(base), str(proj), *flags], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_a_dry_run_shows_the_move_and_touches_nothing(self):
        base, proj = self.fixture()
        code, out = self.upgrade(base, proj)
        self.assertEqual(code, 0, out)
        self.assertIn("UPGRADE_MIGRATED .claude/hooks -> .agents/hooks", out); self.assertIn("UPGRADE_DRY_RUN", out)
        self.assertTrue((proj / ".claude/hooks/guard.py").is_file()); self.assertTrue((proj / "CLAUDE.md").is_file())
        self.assertFalse((proj / ".agents").exists())

    def test_apply_moves_content_keeps_project_state_and_drops_claude_md(self):
        base, proj = self.fixture()
        code, out = self.upgrade(base, proj, "--apply")
        self.assertEqual(code, 0, out)
        self.assertEqual((proj / ".agents/hooks/guard.py").read_text(), "guard v2\n")
        self.assertEqual((proj / ".agents/skills/gate/SKILL.md").read_text(), "gate v2\n")
        self.assertFalse((proj / ".agents/skills/gate/SKILL.md").is_symlink(), "Codex skips a SKILL.md that is a link")
        self.assertTrue((proj / ".agents/commands/gate.md").is_symlink())
        self.assertEqual((proj / ".agents/commands/gate.md").read_text(), "gate v2\n")
        self.assertTrue((proj / ".claude/skills").is_symlink())
        self.assertFalse((proj / ".claude/hooks").exists()); self.assertFalse((proj / ".claude/commands/gate.md").exists())
        self.assertEqual((proj / ".claude/commands/mine.md").read_text(), "my own command\n")
        self.assertFalse((proj / "CLAUDE.md").exists())
        self.assertEqual((proj / "ARCHITECTURE.md").read_text(), "my architecture\n")
        self.assertFalse(list(proj.rglob("*.upgrade-bak")), "untouched base files are updated, not backed up")
        self.assertEqual((proj / "AGENTS.md").read_text(), "my rules\n@.agents/rules/lessons.md\nsee `.agents/skills/gate/SKILL.md` and ARCHITECTURE.md, .claude/settings.json\n")
        code, out = self.upgrade(base, proj, "--apply")
        self.assertNotIn("UPGRADE_MIGRATED", out)


if __name__ == "__main__":
    unittest.main()
