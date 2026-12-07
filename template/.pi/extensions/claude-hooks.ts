// Pi extension: run this project's Claude Code hooks (.claude/settings.json) in Pi.
// Each Pi event goes to .agents/hooks/adapters/claude_compat.py, which normalises it, runs the wired hooks and
// answers {block, reason, context}. Pi loads project extensions only after the project is trusted (/trust).
// A missing python3 or a broken adapter never blocks Pi: the answer then counts as "allow".
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { join } from "node:path";

type Answer = { block: boolean; reason: string; context: string };

function compat(cwd: string, event: string, data: Record<string, unknown>): Answer {
  const adapter = join(cwd, ".agents", "hooks", "adapters", "claude_compat.py");
  if (!existsSync(adapter)) return { block: false, reason: "", context: "" };
  const run = spawnSync("python3", [adapter, "--event", event, "--from", "pi"], {
    cwd,
    input: JSON.stringify({ cwd, ...data }),
    encoding: "utf-8",
    timeout: 650_000,
    env: { ...process.env, CLAUDE_PROJECT_DIR: cwd },
  });
  try {
    return JSON.parse(run.stdout || "{}") as Answer;
  } catch {
    return { block: false, reason: "", context: "" };
  }
}

export default function (pi: any) {
  let started = false;

  pi.on("tool_call", async (event: any, ctx: any) => {
    const answer = compat(ctx.cwd, "PreToolUse", { tool: event.toolName, input: event.input });
    if (answer.block) return { block: true, reason: answer.reason || "blocked by a project hook" };
  });

  pi.on("input", async (event: any, ctx: any) => {
    const answer = compat(ctx.cwd, "UserPromptSubmit", { prompt: event.text });
    if (answer.block) {
      ctx.ui?.notify?.(answer.reason || "blocked by a project hook", "warning");
      return { action: "handled" };
    }
  });

  pi.on("before_agent_start", async (_event: any, ctx: any) => {
    if (started) return;
    started = true;
    const answer = compat(ctx.cwd, "SessionStart", {});
    if (answer.context) return { message: { customType: "project-hooks", content: answer.context, display: false } };
  });

  pi.on("agent_before_settle", async (event: any, ctx: any) => {
    const answer = compat(ctx.cwd, "Stop", {});
    if (!answer.block) return;
    return {
      entries: [...event.entries, { type: "custom_message", customType: "project-hooks", display: true,
        content: "A project hook does not let the turn end yet:\n" + answer.reason }],
      continue: true,
    };
  });

  pi.on("session_shutdown", async (_event: any, ctx: any) => {
    compat(ctx.cwd, "SessionEnd", {});
  });
}
