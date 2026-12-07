#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.8"
# ///
"""
Session traces: traces/YYYY-MM-DD.jsonl, one JSON object per line.

Wired to UserPromptSubmit, Stop and SessionEnd. Each run re-reads the session transcript the agent
runtime keeps (`transcript_path` in the hook input) and rewrites this session's lines, so a run is
idempotent and a turn that was open last time gets closed.

Two kinds of line:
  {"kind": "turn", trace_id, turn_index, title, model, cwd, git_repo, start_ts, user_text (first 600 chars),
   user_tokens (estimate: chars / 4), actions [{tool, args, result, ok, exit_code, error}], assistant_text (full),
   next_user_signal (first 400 chars of the next human message, quotes removed), failed_actions,
   untracked_actions (tool calls with no result in the transcript), duration_s, end_ts}
     duration_s and end_ts are null while the turn is open.
  {"kind": "session", session_id, source, title, model, started_at, ended_at, end_reason, message_count,
   tool_call_count, input_tokens, output_tokens, cost_usd, cwd, git_branch}

A turn goes to the file of the day it started, the session line to the day the session started.
traces/ stays out of git (.gitignore: the turns hold whole replies and command output); values of the project's
.env are still replaced with [REDACTED:NAME] first, in case the folder is shared.
FAILS OPEN: any error exits 0, tracing never breaks a session.
"""
import json, os, re, subprocess, sys
from datetime import datetime
from pathlib import Path

ARGS_LIMIT, RESULT_LIMIT = 2000, 2000


def project_root(cwd):
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    if env:
        return Path(env)
    for folder in [Path(cwd), *Path(cwd).parents]:
        if (folder / ".agents").is_dir():
            return folder
    return Path(cwd)


def secrets(root):
    found = []
    try:
        for line in (root / ".env").read_text(encoding="utf-8").splitlines():
            m = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", line)
            if m:
                value = m.group(2).strip("\"'")
                if len(value) >= 8:
                    found.append((value, m.group(1)))
    except OSError:
        pass
    return found


def text_of(content):
    """Plain text of a message content (a string or a list of blocks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def result_text(content):
    if isinstance(content, list):
        return "\n".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return "" if content is None else str(content)


def is_human(entry):
    if entry.get("type") != "user" or entry.get("isSidechain") or entry.get("isMeta"):
        return False
    content = (entry.get("message") or {}).get("content")
    if isinstance(content, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
        return False
    return bool(text_of(content).strip())


def signal(text):
    """The human's own words: quoted lines, HTML comments and injected reminders removed."""
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    text = re.sub(r"<system-reminder>.*?</system-reminder>", "", text, flags=re.S)
    lines = [l for l in text.splitlines() if not l.lstrip().startswith(">")]
    return " ".join(" ".join(lines).split())


def seconds(start, end):
    try:
        a = datetime.fromisoformat(start.replace("Z", "+00:00"))
        b = datetime.fromisoformat(end.replace("Z", "+00:00"))
        return round((b - a).total_seconds(), 1)
    except (ValueError, AttributeError):
        return None


def git_repo(root):
    try:
        url = subprocess.run(["git", "-C", str(root), "config", "--get", "remote.origin.url"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
        if url:
            return re.sub(r"\.git$", "", re.sub(r"^.*[:/]([^/:]+/[^/]+)$", r"\1", url))
    except Exception:
        pass
    return root.name


def build(entries, session_id, root, event, end_reason):
    title = model = branch = cwd = ""
    cost = None
    turns, results, seen_usage = [], {}, set()
    tokens_in = tokens_out = messages = tool_calls = 0
    first_ts = last_ts = None
    for e in entries:
        kind = e.get("type")
        if kind == "custom-title":
            title = e.get("customTitle") or title
        elif kind == "summary" and not title:
            title = e.get("summary") or ""
        elif kind == "cost-state":
            cost = e.get("totalCostUSD", cost)
        if kind not in ("user", "assistant") or e.get("isSidechain"):
            continue
        ts = e.get("timestamp")
        first_ts, last_ts = first_ts or ts, ts or last_ts
        branch, cwd = e.get("gitBranch") or branch, e.get("cwd") or cwd
        message = e.get("message") or {}
        content = message.get("content")
        if is_human(e):
            messages += 1
            turns.append({"start": ts, "user": text_of(content), "assistant": [], "calls": [], "last": ts, "model": ""})
            continue
        if kind == "user":
            for b in content if isinstance(content, list) else []:
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    results[b.get("tool_use_id")] = b
            if turns:
                turns[-1]["last"] = ts or turns[-1]["last"]
            continue
        model = message.get("model") or model
        usage, mid = message.get("usage") or {}, message.get("id")
        if mid not in seen_usage:
            seen_usage.add(mid); messages += 1
            tokens_in += sum(usage.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
            tokens_out += usage.get("output_tokens") or 0
        if not turns:
            continue
        turn = turns[-1]
        turn["last"], turn["model"] = ts or turn["last"], message.get("model") or turn["model"]
        for b in content if isinstance(content, list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and b.get("text"):
                turn["assistant"].append(b["text"])
            elif b.get("type") == "tool_use":
                tool_calls += 1
                turn["calls"].append(b)

    title = title or signal(turns[0]["user"])[:60] if turns else title
    repo = git_repo(root)
    closing = event in ("Stop", "SessionEnd")
    records = []
    for i, turn in enumerate(turns):
        actions, failed, untracked = [], 0, 0
        for call in turn["calls"]:
            res = results.get(call.get("id"))
            args = json.dumps(call.get("input"), ensure_ascii=False)
            action = {"tool": call.get("name"), "args": args[:ARGS_LIMIT], "result": None, "ok": None, "exit_code": None, "error": None}
            if res is None:
                untracked += 1
            else:
                body = result_text(res.get("content"))
                ok = not res.get("is_error")
                action["result"], action["ok"] = body[:RESULT_LIMIT], ok
                code = re.search(r"Exit code (\d+)", body)
                if call.get("name") in ("Bash", "PowerShell"):
                    action["exit_code"] = int(code.group(1)) if code else (0 if ok else None)
                if not ok:
                    failed += 1
                    action["error"] = body[:400]
            actions.append(action)
        is_last = i == len(turns) - 1
        end_ts = turn["last"] if (not is_last or closing) else None  # the last turn is open until Stop
        records.append({
            "kind": "turn", "trace_id": session_id, "turn_index": i, "title": title, "model": turn["model"] or model,
            "cwd": cwd or str(root), "git_repo": repo, "start_ts": turn["start"],
            "user_text": signal(turn["user"])[:600], "user_tokens": len(turn["user"]) // 4,
            "actions": actions, "assistant_text": "\n\n".join(turn["assistant"]),
            "next_user_signal": signal(turns[i + 1]["user"])[:400] if not is_last else None,
            "failed_actions": failed, "untracked_actions": untracked,
            "duration_s": seconds(turn["start"], end_ts) if end_ts else None, "end_ts": end_ts,
        })
    session = {
        "kind": "session", "session_id": session_id, "source": "claude-code", "title": title, "model": model,
        "started_at": first_ts, "ended_at": last_ts if event == "SessionEnd" else None,
        "end_reason": end_reason if event == "SessionEnd" else None, "message_count": messages,
        "tool_call_count": tool_calls, "input_tokens": tokens_in, "output_tokens": tokens_out,
        "cost_usd": cost, "cwd": cwd or str(root), "git_branch": branch,
    }
    return records, session


def day(ts):
    return (ts or datetime.now().isoformat())[:10]


def write(root, session_id, records, session, masks):
    folder = root / "traces"
    folder.mkdir(exist_ok=True)
    by_day = {}
    for rec in records:
        by_day.setdefault(day(rec["start_ts"]), []).append(rec)
    by_day.setdefault(day(session["started_at"]), []).append(session)
    for name, recs in by_day.items():
        path = folder / (name + ".jsonl")
        kept = []
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                try:
                    old = json.loads(line)
                except ValueError:
                    continue
                if old.get("trace_id") != session_id and old.get("session_id") != session_id:
                    kept.append(line)
        fresh = []
        for rec in recs:
            line = json.dumps(rec, ensure_ascii=False)
            for value, var in masks:
                line = line.replace(json.dumps(value, ensure_ascii=False)[1:-1], "[REDACTED:%s]" % var)
            fresh.append(line)
        tmp = path.with_suffix(".jsonl.tmp")
        tmp.write_text("\n".join(kept + fresh) + "\n", encoding="utf-8")
        os.replace(tmp, path)


def main():
    try:
        data = json.load(sys.stdin)
        transcript = Path(data.get("transcript_path") or "")
        if not transcript.is_file():
            sys.exit(0)
        entries = []
        for line in transcript.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                entries.append(json.loads(line))
            except ValueError:
                continue
        root = project_root(data.get("cwd") or os.getcwd())
        session_id = data.get("session_id") or transcript.stem
        records, session = build(entries, session_id, root, data.get("hook_event_name", ""), data.get("reason"))
        if records:
            write(root, session_id, records, session, secrets(root))
    except Exception:
        pass
    sys.exit(0)


if __name__ == "__main__":
    main()
