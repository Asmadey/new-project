"""Tests for template/.agents/hooks/adapters/claude_compat.py: the project's Claude Code hooks run for other agents.
Run: python3 -m unittest tests/test_hook_adapter.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ADAPTER = ROOT / "template/.agents/hooks/adapters/claude_compat.py"
sys.path.insert(0, str(ADAPTER.parent))
import claude_compat as compat  # noqa: E402


def call(project, event, data, source="pi"):
    p = subprocess.run([sys.executable, str(ADAPTER), "--event", event, "--from", source], input=json.dumps(data),
                       capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"})
    return json.loads(p.stdout)


def project_with(hooks):
    """A throwaway project whose settings wire the given {event: [command, ...]} hooks."""
    d = Path(tempfile.mkdtemp()).resolve()
    (d / ".claude").mkdir()
    (d / ".agents").mkdir()
    settings = {"hooks": {ev: [{"matcher": "Bash", "hooks": [{"type": "command", "command": c} for c in cmds]}]
                          if ev == "PreToolUse" else [{"hooks": [{"type": "command", "command": c} for c in cmds]}]
                          for ev, cmds in hooks.items()}}
    (d / ".claude/settings.json").write_text(json.dumps(settings))
    return d


def script(d, name, body):
    p = d / name
    p.write_text("import json, sys\ndata = json.load(sys.stdin)\n" + body)
    return f'"{sys.executable}" "{p}"'


class Normalize(unittest.TestCase):
    def test_tool_names_and_arguments_take_the_claude_form(self):
        self.assertEqual(compat.normalize("bash", {"command": "ls"}), ("Bash", {"command": "ls"}))
        self.assertEqual(compat.normalize("read", {"path": "a.py"}), ("Read", {"path": "a.py", "file_path": "a.py"}))
        self.assertEqual(compat.normalize("edit", {"filePath": "a.py", "oldString": "x", "newString": "y"}),
                         ("Edit", {"file_path": "a.py", "old_string": "x", "new_string": "y"}))
        self.assertEqual(compat.normalize("grep", {"pattern": "k", "path": "src"}), ("Grep", {"pattern": "k", "path": "src"}))
        self.assertEqual(compat.normalize("web_fetch", {"url": "u"})[0], "WebFetch")


class Decisions(unittest.TestCase):
    def test_exit_2_and_deny_block_other_failures_do_not(self):
        d = project_with({})
        settings = json.loads((d / ".claude/settings.json").read_text())
        settings["hooks"]["PreToolUse"] = [{"matcher": "Bash", "hooks": [
            {"type": "command", "command": script(d, "two.py", "if 'rm' in data['tool_input']['command']: print('no rm', file=sys.stderr); sys.exit(2)\n")},
            {"type": "command", "command": script(d, "crash.py", "raise SystemExit(1)\n")}]},
            {"matcher": "Read", "hooks": [{"type": "command", "command": script(d, "deny.py",
             "print(json.dumps({'hookSpecificOutput': {'permissionDecision': 'deny', 'permissionDecisionReason': 'secret ' + data['tool_input']['file_path']}}))\n")}]}]
        (d / ".claude/settings.json").write_text(json.dumps(settings))
        out = call(d, "PreToolUse", {"tool": "bash", "input": {"command": "rm -rf build"}, "cwd": str(d)})
        self.assertTrue(out["block"])
        self.assertIn("no rm", out["reason"])
        self.assertFalse(call(d, "PreToolUse", {"tool": "bash", "input": {"command": "ls"}, "cwd": str(d)})["block"])
        out = call(d, "PreToolUse", {"tool": "read", "input": {"filePath": "/x/.ssh/id_rsa"}, "cwd": str(d)}, "opencode")
        self.assertTrue(out["block"])
        self.assertIn("secret /x/.ssh/id_rsa", out["reason"])

    def test_broken_settings_fail_open(self):
        d = project_with({})
        (d / ".claude/settings.json").write_text("{not json")
        self.assertEqual(call(d, "PreToolUse", {"tool": "bash", "input": {"command": "rm -rf /"}, "cwd": str(d)})["block"], False)

    def test_session_start_context_is_passed_on(self):
        d = project_with({})
        settings = {"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": script(d, "ctx.py",
                    "print(json.dumps({'hookSpecificOutput': {'additionalContext': 'NOTES: next step'}}))\n")}]}]}}
        (d / ".claude/settings.json").write_text(json.dumps(settings))
        self.assertEqual(call(d, "SessionStart", {"cwd": str(d)})["context"], "NOTES: next step")


class Stop(unittest.TestCase):
    def test_repeated_blocks_are_counted_and_capped_and_a_prompt_resets(self):
        d = project_with({})
        settings = {"hooks": {
            "Stop": [{"hooks": [{"type": "command", "command": script(d, "stop.py",
                      "print('active' if data['stop_hook_active'] else 'first', file=sys.stderr); sys.exit(2)\n")}]}],
            "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "true"}]}]}}
        (d / ".claude/settings.json").write_text(json.dumps(settings))
        first = call(d, "Stop", {"cwd": str(d)})
        self.assertTrue(first["block"])
        self.assertEqual(first["reason"], "first")
        self.assertEqual(call(d, "Stop", {"cwd": str(d)})["reason"], "active")
        call(d, "Stop", {"cwd": str(d)})
        released = call(d, "Stop", {"cwd": str(d)})
        self.assertFalse(released["block"])
        self.assertIn("letting it through", released["context"])
        call(d, "Stop", {"cwd": str(d)})
        call(d, "UserPromptSubmit", {"cwd": str(d), "prompt": "go on"})
        self.assertFalse((d / ".agents/state/stop_count").exists())
        self.assertEqual(call(d, "Stop", {"cwd": str(d)})["reason"], "first")


@unittest.skipUnless(shutil.which("uv"), "uv runs the real hooks")
class RealHooks(unittest.TestCase):
    """The core hooks of an installed project, reached through the adapter the way Pi and OpenCode would."""

    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp()).resolve() / "p"
        subprocess.run([sys.executable, str(ROOT / "wizard/apply.py"), "copy", str(cls.d), "--core"], check=True, capture_output=True)

    def test_secrets_and_rm_are_blocked_for_pi_and_opencode(self):
        home = str(Path.home())
        cases = [("pi", "read", {"path": home + "/.ssh/id_rsa"}), ("opencode", "read", {"filePath": home + "/.aws/credentials"}),
                 ("pi", "bash", {"command": "rm -rf ~/"}), ("opencode", "bash", {"command": "cat ~/.ssh/id_ed25519"})]
        for source, tool, given in cases:
            with self.subTest(source=source, tool=tool, given=given):
                self.assertTrue(call(self.d, "PreToolUse", {"tool": tool, "input": given, "cwd": str(self.d)}, source)["block"])

    def test_ordinary_work_passes(self):
        for tool, given in (("bash", {"command": "ls -la"}), ("read", {"path": "AGENTS.md"}), ("edit", {"filePath": "NOTES.md"})):
            with self.subTest(tool=tool):
                self.assertFalse(call(self.d, "PreToolUse", {"tool": tool, "input": given, "cwd": str(self.d)})["block"])

    def test_stop_button_blocks_every_tool(self):
        (self.d / ".agent-stop").write_text("")
        try:
            self.assertTrue(call(self.d, "PreToolUse", {"tool": "read", "input": {"path": "AGENTS.md"}, "cwd": str(self.d)})["block"])
        finally:
            (self.d / ".agent-stop").unlink()


if __name__ == "__main__":
    unittest.main()


class UpdateRunsTheNewInstaller(unittest.TestCase):
    def test_after_a_pull_the_command_continues_in_the_new_install_sh(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        git = lambda cwd, *a: subprocess.run(["git", "-C", str(cwd), *a], check=True, capture_output=True, text=True)
        work = tmp / "work"
        shutil.copytree(ROOT, work, symlinks=True, ignore=shutil.ignore_patterns(".git", ".env", "__pycache__", ".bb", "integrations"))
        git(work, "init", "-q", "-b", "main"); git(work, "add", "-A"); git(work, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "v1")
        subprocess.run(["git", "clone", "-q", "--bare", str(work), str(tmp / "origin.git")], check=True)
        subprocess.run(["git", "clone", "-q", str(tmp / "origin.git"), str(tmp / "base")], check=True)
        text = (work / "install.sh").read_text().replace('echo "OK: команда new-project готова', 'echo "OK_V2: команда new-project готова')
        (work / "install.sh").write_text(text)
        git(work, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "v2")
        git(work, "push", "-q", str(tmp / "origin.git"), "main")
        home = tmp / "home"; (home / ".claude").mkdir(parents=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("NEW_PROJECT_", "CLAUDE_CONFIG"))}
        env.update(HOME=str(home), NEW_PROJECT_BIN=str(home / "bin"))
        p = subprocess.run(["bash", str(tmp / "base/install.sh"), "--setup"], env=env, capture_output=True, text=True)
        out = p.stdout + p.stderr
        self.assertEqual(p.returncode, 0, out)
        self.assertIn("UPDATE_OK", out)
        self.assertIn("OK_V2:", out)


HARNESS_JS = r"""
import { pathToFileURL } from "node:url";
const [kind, file] = process.argv.slice(2);
const mod = await import(pathToFileURL(file).href);
const results = [];
const home = process.env.HOME;
if (kind === "opencode") {
  const hooks = {};
  const ctx = { tool: { hook: async (n, f) => { hooks["tool." + n] = f; } },
                session: { hook: async (n, f) => { hooks["session." + n] = f; }, synthetic: async (x) => results.push(["synthetic", x.text]) } };
  await mod.default.setup(ctx);
  for (const [tool, input] of [["read", { filePath: home + "/.ssh/id_rsa" }], ["bash", { command: "ls -la" }]]) {
    try { await hooks["tool.execute.before"]({ tool, input, sessionID: "s1" }); results.push([tool, "allowed"]); }
    catch (e) { results.push([tool, "blocked: " + e.message]); }
  }
} else {
  const handlers = {};
  mod.default({ on: (n, f) => { handlers[n] = f; } });
  const ctx = { cwd: process.cwd(), ui: { notify() {} } };
  for (const [toolName, input] of [["read", { path: home + "/.ssh/id_rsa" }], ["bash", { command: "ls -la" }]]) {
    const r = await handlers["tool_call"]({ toolName, input }, ctx);
    results.push([toolName, r && r.block ? "blocked: " + r.reason : "allowed"]);
  }
}
console.log(JSON.stringify(results));
"""


def node_strips_types():
    if not shutil.which("node"):
        return False
    return subprocess.run(["node", "--experimental-strip-types", "-e", "0"], capture_output=True).returncode == 0


@unittest.skipUnless(node_strips_types() and shutil.which("uv"), "Node 22.6+ runs the TypeScript wrappers, uv the hooks")
class AgentWrappers(unittest.TestCase):
    """The Pi extension and the OpenCode plugin, loaded in Node with a stand-in agent API, reach the real core hooks."""

    @classmethod
    def setUpClass(cls):
        cls.d = Path(tempfile.mkdtemp()).resolve() / "p"
        subprocess.run([sys.executable, str(ROOT / "wizard/apply.py"), "copy", str(cls.d), "--core"], check=True, capture_output=True)
        stub = cls.d / "node_modules/@opencode/plugin"
        stub.mkdir(parents=True)
        (stub / "package.json").write_text('{"name": "@opencode/plugin", "type": "module", "main": "index.js"}')
        (stub / "index.js").write_text("export const Plugin = { define: (p) => p };\n")
        (cls.d / "harness.mjs").write_text(HARNESS_JS)

    def run_wrapper(self, kind, rel):
        dst = self.d / ("wrap-" + kind + ".ts")
        shutil.copy(ROOT / "template" / rel, dst)
        p = subprocess.run(["node", "--experimental-strip-types", str(self.d / "harness.mjs"), kind, str(dst)],
                           cwd=self.d, capture_output=True, text=True, timeout=300)
        self.assertEqual(p.returncode, 0, p.stderr[-2000:])
        return dict(json.loads(p.stdout.strip().splitlines()[-1]))

    def test_opencode_plugin_blocks_secrets_and_allows_work(self):
        r = self.run_wrapper("opencode", ".opencode/plugins/claude-hooks.ts")
        self.assertTrue(r["read"].startswith("blocked"), r)
        self.assertEqual(r["bash"], "allowed")

    def test_pi_extension_blocks_secrets_and_allows_work(self):
        r = self.run_wrapper("pi", ".pi/extensions/claude-hooks.ts")
        self.assertTrue(r["read"].startswith("blocked"), r)
        self.assertEqual(r["bash"], "allowed")


class ClaudeIO(unittest.TestCase):
    """--io claude: DeepSeek Harness's bridge sends Claude Code payloads with its own tool names."""

    def run_io(self, project, event, payload):
        return subprocess.run([sys.executable, str(ADAPTER), "--event", event, "--from", "dsh", "--io", "claude"],
                              input=json.dumps(payload), capture_output=True, text=True,
                              env={k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"})

    def test_lowercase_tool_names_reach_claude_matchers_and_block_with_exit_2(self):
        d = project_with({})
        settings = {"hooks": {"PreToolUse": [{"matcher": "Read", "hooks": [{"type": "command", "command": script(d, "r.py",
                    "if '.ssh' in data['tool_input']['file_path']: print('machine credential', file=sys.stderr); sys.exit(2)\n")}]}],
                    "SessionStart": [{"hooks": [{"type": "command", "command": script(d, "s.py", "print('NOTES: step 2')\n")}]}]}}
        (d / ".claude/settings.json").write_text(json.dumps(settings))
        p = self.run_io(d, "PreToolUse", {"tool_name": "read", "tool_input": {"file_path": "/h/.ssh/id_rsa"}, "cwd": str(d)})
        self.assertEqual(p.returncode, 2)
        self.assertIn("machine credential", p.stderr)
        p = self.run_io(d, "PreToolUse", {"tool_name": "read", "tool_input": {"file_path": "README.md"}, "cwd": str(d)})
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        p = self.run_io(d, "SessionStart", {"cwd": str(d), "source": "startup"})
        self.assertEqual(json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"], "NOTES: step 2")

    def test_stop_blocks_are_capped_for_the_bridge(self):
        d = project_with({})
        settings = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": script(d, "st.py", "print('tests red', file=sys.stderr); sys.exit(2)\n")}]}]}}
        (d / ".claude/settings.json").write_text(json.dumps(settings))
        codes = [self.run_io(d, "Stop", {"cwd": str(d), "stop_hook_active": False}).returncode for _ in range(4)]
        self.assertEqual(codes, [2, 2, 2, 0])

    def test_the_bridge_steering_the_stop_reason_back_does_not_reset_the_cap(self):
        # DSH's bridge hands a Stop block back as a steered user message, which fires UserPromptSubmit with the
        # reason as the prompt; resetting the count there let a failing Stop hook loop forever (seen live: 236 Stops).
        d = project_with({})
        settings = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": script(d, "st.py", "print('tests red', file=sys.stderr); sys.exit(2)\n")}]}],
                              "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "true"}]}]}}
        (d / ".claude/settings.json").write_text(json.dumps(settings))
        codes = []
        for _ in range(4):
            stop = self.run_io(d, "Stop", {"cwd": str(d), "stop_hook_active": False})
            codes.append(stop.returncode)
            if stop.returncode == 2:
                self.run_io(d, "UserPromptSubmit", {"cwd": str(d), "prompt": stop.stderr.strip()})
        self.assertEqual(codes, [2, 2, 2, 0])
        self.run_io(d, "Stop", {"cwd": str(d), "stop_hook_active": False})
        self.run_io(d, "UserPromptSubmit", {"cwd": str(d), "prompt": "a new task from the human"})
        self.assertFalse((d / ".agents/state/stop_count").exists())

    def test_template_dsh_config_wires_every_bridge_event_through_the_adapter(self):
        hooks = json.loads((ROOT / "template/.dsh/hooks.json").read_text())["hooks"]
        self.assertEqual(sorted(hooks), ["PreToolUse", "SessionStart", "Stop", "UserPromptSubmit"])
        for event, groups in hooks.items():
            command = groups[0]["hooks"][0]["command"]
            self.assertIn("claude_compat.py", command)
            self.assertIn(f"--event {event} --from dsh --io claude", command)
        patch = (ROOT / "template/.dsh/cordis.patch.yml").read_text()
        self.assertIn("@deepseek-ai/dsh-hooks-claude-code", patch)
        self.assertIn("configPath: ./.dsh/hooks.json", patch)


@unittest.skipUnless(shutil.which("uv"), "uv runs the real hooks")
class ClaudeIORealHooks(unittest.TestCase):
    def test_bridge_payloads_hit_the_real_core_hooks(self):
        d = Path(tempfile.mkdtemp()).resolve() / "p"
        subprocess.run([sys.executable, str(ROOT / "wizard/apply.py"), "copy", str(d), "--core"], check=True, capture_output=True)
        cmd = json.loads((ROOT / "template/.dsh/hooks.json").read_text())["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        cmd = cmd.replace("${CLAUDE_PROJECT_DIR}", str(d))
        run = lambda payload: subprocess.run(cmd, shell=True, cwd=d, input=json.dumps(payload), capture_output=True, text=True,
                                             env=dict(os.environ, CLAUDE_PROJECT_DIR=str(d)))
        blocked = run({"tool_name": "read", "tool_input": {"file_path": str(Path.home() / ".ssh/id_rsa")}, "cwd": str(d)})
        self.assertEqual(blocked.returncode, 2, blocked.stderr)
        self.assertIn("BLOCKED", blocked.stderr)
        self.assertEqual(run({"tool_name": "bash", "tool_input": {"command": "ls"}, "cwd": str(d)}).returncode, 0)

    def test_uv_hooks_still_decide_when_the_sandbox_denies_the_uv_cache(self):
        # Found live with DSH 0.2.2-rc.5: the bridge runs hooks in the workspace-write sandbox, where uv cannot open
        # ~/.cache/uv and exits 2 before the hook starts; that exit 2 read as a block refused every tool call.
        d = Path(tempfile.mkdtemp()).resolve() / "p"
        subprocess.run([sys.executable, str(ROOT / "wizard/apply.py"), "copy", str(d), "--core"], check=True, capture_output=True)
        denied = Path(tempfile.mkdtemp()) / "ro"
        denied.mkdir()
        denied.chmod(0o500)
        self.addCleanup(denied.chmod, 0o700)
        cmd = json.loads((ROOT / "template/.dsh/hooks.json").read_text())["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        cmd = cmd.replace("${CLAUDE_PROJECT_DIR}", str(d))
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(d), UV_CACHE_DIR=str(denied / "uv"))
        run = lambda payload: subprocess.run(cmd, shell=True, cwd=d, input=json.dumps(payload), capture_output=True,
                                             text=True, env=env)
        allowed = run({"tool_name": "write", "tool_input": {"file_path": "NOTES.md", "content": "x"}, "cwd": str(d)})
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        blocked = run({"tool_name": "write", "tool_input": {"file_path": "deploy.pem", "content": "x"}, "cwd": str(d)})
        self.assertEqual(blocked.returncode, 2, blocked.stderr)
        self.assertIn("BLOCKED", blocked.stderr)
