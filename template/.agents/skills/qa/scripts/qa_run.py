#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["jev-ultrafast @ git+https://github.com/browser-use/jev-ultrafast@1231850a0bf1a0c0341fe408ef1668dbbfdfac46"]
# ///
"""Browser QA runner: drives the running app with jev-ultrafast, then checks the outcome itself.

    uv run .agents/skills/qa/scripts/qa_run.py                    all scenarios in qa/scenarios.json
    uv run .agents/skills/qa/scripts/qa_run.py --only signup      one scenario
    uv run .agents/skills/qa/scripts/qa_run.py --check            validate the scenarios file, no browser
    uv run .agents/skills/qa/scripts/qa_run.py --url http://localhost:3000 \\
        --goal "Open the pricing page" --expect-text "Pricing"     ad hoc, nothing saved

The agent's own DONE is never the verdict. A scenario passes only when the agent finished AND
every expectation holds on the final page; a scenario with no expectations is UNVERIFIED, which
fails. Markers on stdout (one per scenario, then a total):

    QA_SCENARIO name=signup status=PASS|FAIL|BLOCKED|UNVERIFIED ms=1840 actions=6 [reason=...]
    QA_PASSED scenarios=3        exit 0
    QA_FAILED passed=1 failed=2  exit 1
    QA_ERROR <what is missing>   exit 3 (no key, app not running, no browser, bad scenarios file)

Hosts: only localhost, *.localhost and *.test unless --allow-host names another one. The agent
uses your real Chrome profile, so a run that leaves the allowed hosts is stopped.
Keys: TYPESAFE_API_KEY if set; otherwise OPENROUTER_API_KEY (environment or the project's .env),
sent to OpenRouter's Jev endpoint. Page text of the app under test goes to that provider.
Traces: logs/qa/<name>.json (final page, actions, verdict) for the reviewer.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlparse

SCENARIOS_FILE = "qa/scenarios.json"
TYPESAFE_URL = "https://api.typesafe.ai/v1/systemone"
OPENROUTER_JEV_URL = "https://openrouter.ai/api/alpha/decisions"
OPENROUTER_BASE = "https://openrouter.ai/api/v1"
EXPECT_KEYS = {"url_contains", "url_path", "title_contains", "text_contains", "text_absent"}


class SetupError(Exception):
    """The run cannot start: reported as QA_ERROR, exit 3."""


def allowed_host(url, extra=()):
    host = (urlparse(url).hostname or "").lower()
    local = host in ("localhost", "127.0.0.1", "::1") or host.endswith((".localhost", ".test"))
    return bool(host) and (local or host in {h.lower() for h in extra})


def as_list(value):
    return [value] if isinstance(value, str) else list(value or [])


def load_scenarios(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SetupError(f"no scenarios file: {path}. Write it before the code it checks (skill `qa`)") from None
    except json.JSONDecodeError as error:
        raise SetupError(f"{path} is not valid JSON: {error}") from None
    base, scenarios = data.get("base_url", ""), data.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        raise SetupError(f"{path} has no scenarios")
    seen, result = set(), []
    for item in scenarios:
        name = item.get("name", "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name) or name in seen:
            raise SetupError(f"scenario name must be unique kebab-case: {name!r}")
        seen.add(name)
        goals = as_list(item.get("goals") or item.get("goal"))
        if not goals or not all(isinstance(g, str) and g.strip() for g in goals):
            raise SetupError(f"scenario {name}: needs at least one goal")
        expect = item.get("expect") or {}
        unknown = set(expect) - EXPECT_KEYS
        if unknown:
            raise SetupError(f"scenario {name}: unknown expectation {sorted(unknown)}; allowed: {sorted(EXPECT_KEYS)}")
        url = urljoin(base.rstrip("/") + "/", item.get("path", "").lstrip("/")) if base else item.get("url", "")
        if not urlparse(url).scheme.startswith("http"):
            raise SetupError(f"scenario {name}: needs base_url + path or an absolute url")
        result.append({"name": name, "url": url, "goals": goals, "expect": expect})
    return result


def unmet(expect, page):
    """Expectations that do not hold on the final page, as readable strings."""
    url, title, text = page.get("url", ""), page.get("title", ""), page.get("text", "")
    problems = []
    for needle in as_list(expect.get("url_contains")):
        if needle not in url:
            problems.append(f"url lacks {needle!r} (is {url})")
    if "url_path" in expect and urlparse(url).path.rstrip("/") != str(expect["url_path"]).rstrip("/"):
        problems.append(f"path is {urlparse(url).path!r}, expected {expect['url_path']!r}")
    for needle in as_list(expect.get("title_contains")):
        if needle.lower() not in title.lower():
            problems.append(f"title lacks {needle!r}")
    for needle in as_list(expect.get("text_contains")):
        if needle.lower() not in text.lower():
            problems.append(f"page lacks text {needle!r}")
    for needle in as_list(expect.get("text_absent")):
        if needle.lower() in text.lower():
            problems.append(f"page shows forbidden text {needle!r}")
    return problems


def run_scenario(scenario, agent_factory, *, allow_hosts=(), max_actions=40):
    """Returns {name, status, reason, ms, actions, page}. Never raises for a failing scenario."""
    started, state, reason, status = time.perf_counter(), {}, "", "BLOCKED"
    try:
        with agent_factory(scenario["url"], scenario["goals"]) as agent:
            for state in agent.run():
                page_url = (state.get("page") or {}).get("url", "")
                if page_url and not allowed_host(page_url, allow_hosts):
                    reason = f"left the allowed hosts: {urlparse(page_url).hostname}"
                    break
                if len(state.get("history") or []) >= max_actions:
                    reason = f"no result after {max_actions} actions"
                    break
            else:
                if state.get("status") == "done":
                    status = "DONE"
                else:
                    reason = "the agent reported it is blocked"
    except SetupError:
        raise
    except Exception as error:  # noqa: BLE001 - model, browser or page failure: this scenario is blocked
        reason = f"{type(error).__name__}: {' '.join(str(error).split())[:160]}"
    page = {k: (state.get("page") or {}).get(k, "") for k in ("url", "title", "text")}
    if status == "DONE":
        problems = unmet(scenario["expect"], page)
        if not scenario["expect"]:
            status, reason = "UNVERIFIED", "no expectations: the agent's DONE is not evidence"
        elif problems:
            status, reason = "FAIL", "; ".join(problems)
        else:
            status = "PASS"
    actions = [{k: h.get(k) for k in ("action", "kind", "text", "page_changed")} for h in (state.get("history") or [])]
    return {"name": scenario["name"], "status": status, "reason": reason, "actions": len(actions), "trace": actions,
            "ms": round((time.perf_counter() - started) * 1000), "page": page, "goals": scenario["goals"],
            "expect": scenario["expect"]}


def read_dotenv_key(start, name):
    for folder in (start, *start.parents):
        try:
            for line in (folder / ".env").read_text(encoding="utf-8").splitlines():
                key, sep, value = line.strip().removeprefix("export ").partition("=")
                if sep and key.strip() == name and value.strip().strip("\"'"):
                    return value.strip().strip("\"'")
        except OSError:
            continue
    return ""


def openrouter_redirect(original_post, key, model):
    """jev-ultrafast posts to TypeSafe; with only an OpenRouter key, send the same body to OpenRouter's Jev."""
    def post_json(url, _key, body):
        if url != TYPESAFE_URL:
            return original_post(url, _key, body)
        result = original_post(OPENROUTER_JEV_URL, key, {**body, "model": model})
        result.setdefault("model", model)
        return result
    return post_json


def real_agent_factory(project):
    """Wire keys, then return jev-ultrafast's Agent class."""
    if not os.environ.get("TYPESAFE_API_KEY"):
        key = os.environ.get("OPENROUTER_API_KEY") or read_dotenv_key(project, "OPENROUTER_API_KEY")
        if not key:
            raise SetupError("no key: set TYPESAFE_API_KEY, or OPENROUTER_API_KEY in the environment or the project's .env")
        from jev_ultrafast import model
        model.post_json = openrouter_redirect(model.post_json, key, os.environ.get("JEV_MODEL", "typesafe/jev-1.13"))
        os.environ["TYPESAFE_API_KEY"] = "via-openrouter"  # jev-ultrafast reads it; the redirect never sends it
        os.environ.setdefault("TEXT_MODEL_API_KEY", key)
        os.environ.setdefault("TEXT_MODEL_BASE_URL", OPENROUTER_BASE)
        os.environ.setdefault("TEXT_MODEL", "inception/mercury-2.5")
        os.environ.setdefault("TEXT_MODEL_REASONING", "none")
    from jev_ultrafast import Agent
    return Agent


def reachable(url):
    try:
        urllib.request.urlopen(urllib.request.Request(url, method="GET"), timeout=5)  # noqa: S310 - host is allowlisted
    except urllib.error.HTTPError:
        return True  # the app answered, even if with an error page
    except Exception:  # noqa: BLE001
        return False
    return True


def main(argv=None, agent_factory=None, project=None):
    parser = argparse.ArgumentParser(description="Browser QA with jev-ultrafast and independent outcome checks.")
    parser.add_argument("--only", action="append", help="run only this scenario (repeatable)")
    parser.add_argument("--check", action="store_true", help="validate the scenarios file and exit")
    parser.add_argument("--url"); parser.add_argument("--goal", action="append")
    parser.add_argument("--expect-text", action="append"); parser.add_argument("--expect-url")
    parser.add_argument("--allow-host", action="append", default=[])
    parser.add_argument("--max-actions", type=int, default=40)
    args = parser.parse_args(argv)
    project = Path(project or os.environ.get("CLAUDE_PROJECT_DIR") or ".").resolve()
    try:
        if args.url:
            if not args.goal:
                raise SetupError("--url needs --goal")
            expect = {k: v for k, v in (("text_contains", args.expect_text), ("url_contains", args.expect_url)) if v}
            scenarios = [{"name": "adhoc", "url": args.url, "goals": args.goal, "expect": expect}]
        else:
            scenarios = load_scenarios(project / SCENARIOS_FILE)
            if args.only:
                missing = set(args.only) - {s["name"] for s in scenarios}
                if missing:
                    raise SetupError(f"no such scenario: {sorted(missing)}")
                scenarios = [s for s in scenarios if s["name"] in args.only]
        for scenario in scenarios:
            if not allowed_host(scenario["url"], args.allow_host):
                raise SetupError(f"host not allowed: {urlparse(scenario['url']).hostname}. Local hosts only; "
                                 f"another host needs the human's explicit --allow-host")
        if args.check:
            print(f"QA_CHECK_OK scenarios={len(scenarios)} unverified={sum(1 for s in scenarios if not s['expect'])}")
            return 0
        if agent_factory is None:
            if not reachable(scenarios[0]["url"]):
                raise SetupError(f"app is not running at {scenarios[0]['url']}: start it first (see AGENTS.md, dev command)")
            agent_factory = real_agent_factory(project)
    except SetupError as error:
        print(f"QA_ERROR {error}")
        return 3
    failed = 0
    logs = project / "logs" / "qa"
    for scenario in scenarios:
        result = run_scenario(scenario, agent_factory, allow_hosts=args.allow_host, max_actions=args.max_actions)
        failed += result["status"] != "PASS"
        line = f"QA_SCENARIO name={result['name']} status={result['status']} ms={result['ms']} actions={result['actions']}"
        print(line + (f" reason={result['reason']}" if result["reason"] else ""), flush=True)
        try:
            logs.mkdir(parents=True, exist_ok=True)
            trace = {**result, "page": {**result["page"], "text": result["page"]["text"][:6000]}}
            (logs / f"{result['name']}.json").write_text(json.dumps(trace, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    if failed:
        print(f"QA_FAILED passed={len(scenarios) - failed} failed={failed}")
        return 1
    print(f"QA_PASSED scenarios={len(scenarios)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
