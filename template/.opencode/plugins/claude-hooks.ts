// OpenCode plugin: run this project's Claude Code hooks (.claude/settings.json) in OpenCode.
// Tool calls and the end of a turn go to .agents/hooks/adapters/claude_compat.py, which normalises them, runs the
// wired hooks and answers {block, reason, context}. API checked against the OpenCode V2 Promise plugin sources:
// a throw from "execute.before" rejects that one call; "experimental.idle" can admit one more message before the
// session goes idle (it cannot forbid stopping: a failing Stop hook becomes a request to continue, at most three
// times in a row, a limit the adapter keeps). Session start context comes from "instructions" in opencode.jsonc.
// A missing python3 or a broken adapter never blocks OpenCode.
import { Plugin } from "@opencode/plugin"
import { spawnSync } from "node:child_process"
import { existsSync } from "node:fs"
import { join } from "node:path"

type Answer = { block: boolean; reason: string; context: string }

function compat(cwd: string, event: string, data: Record<string, unknown>): Answer {
  const adapter = join(cwd, ".agents", "hooks", "adapters", "claude_compat.py")
  if (!existsSync(adapter)) return { block: false, reason: "", context: "" }
  const run = spawnSync("python3", [adapter, "--event", event, "--from", "opencode"], {
    cwd,
    input: JSON.stringify({ cwd, ...data }),
    encoding: "utf-8",
    timeout: 650_000,
    env: { ...process.env, CLAUDE_PROJECT_DIR: cwd },
  })
  try {
    return JSON.parse(run.stdout || "{}") as Answer
  } catch {
    return { block: false, reason: "", context: "" }
  }
}

export default Plugin.define({
  id: "claude-hooks",
  setup: async (ctx: any) => {
    const cwd = process.cwd()
    await ctx.tool.hook("execute.before", (event: any) => {
      const answer = compat(cwd, "PreToolUse", { tool: event.tool, input: event.input, session_id: event.sessionID })
      if (answer.block) throw new Error(answer.reason || "blocked by a project hook")
    })
    await ctx.session.hook("experimental.idle", async (event: any) => {
      if (event.background.some((work: any) => work.sessionID === event.sessionID)) return
      const answer = compat(cwd, "Stop", { session_id: event.sessionID })
      if (answer.block)
        await ctx.session.synthetic({ sessionID: event.sessionID, text: "A project hook does not let the turn end yet:\n" + answer.reason })
    })
  },
})
