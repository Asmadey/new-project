#!/usr/bin/env python3
"""Install wizard in the browser: serves wizard/ui, takes the choice, installs it with install.sh --profile.

Usage: serve.py <project-dir> [--port N] [--open | --no-open]

Listens on 127.0.0.1 only. Every request needs the one-time token printed in WIZARD_URL (query ?t= or header
X-Wizard-Token); the token is shown only to whoever started the server. The browser can send nothing but module
ids from wizard/catalog.json and short answers; there is no endpoint that runs a given command. /api/plan only
reads: what the chosen modules would remove from an installed project. The server stops
2 minutes after the install finishes, or after 30 minutes without requests.
Output markers: WIZARD_URL <url>, WIZARD_PORT <n>, WIZARD_LOG <line>, WIZARD_DONE code=<n>, WIZARD_IDLE.
"""
import json, os, secrets, shutil, socket, subprocess, sys, tempfile, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apply as wizard  # noqa: E402

UI = Path(__file__).resolve().parent / "ui"
STATIC = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/app.css": ("app.css", "text/css")}
IDLE_LIMIT, AFTER_DONE = 30 * 60, 120
MAX_ANSWER = 4000
ANSWER_KEYS = {"harness", "ui", "stack", "planning", "vision_mode"}


def env_keys(path):
    """Names of keys that have a non-empty value in a .env file. Values are never read out of this function."""
    names = set()
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("export "):
                line = line[7:]
            if "=" in line and not line.startswith("#"):
                name, value = line.split("=", 1)
                if value.strip().strip("\"'"):
                    names.add(name.strip())
    return names


class Wizard:
    def __init__(self, project, catalog):
        self.project, self.catalog = Path(project).resolve(), catalog
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.log, self.code, self.started, self.finished_at = [], None, False, None
        self.last_seen = time.time()

    def state(self):
        cat, profile_path = self.catalog, self.project / wizard.PROFILE
        installed = json.loads(profile_path.read_text(encoding="utf-8")) if profile_path.is_file() else None
        legacy = installed is None and (self.project / "AGENTS.md").is_file() and (self.project / ".agents").is_dir()
        tools = set(cat["core"].get("tools", []))
        keys = set()
        modules = {}
        for mid, mod in cat["modules"].items():
            tools |= set(mod.get("tools", []))
            keys |= set(mod.get("keys", []))
            modules[mid] = {k: mod.get(k) for k in ("title", "desc", "default", "experimental", "tokens", "tools", "keys", "step", "note", "harness", "when")}
            modules[mid]["weight"] = wizard.module_weight(mod)
        have_keys = env_keys(self.project / ".env") | env_keys(wizard.TEMPLATE / ".env")
        return {
            "project": self.project.name, "path": str(self.project),
            "steps": cat["steps"], "modules": modules,
            "core_weight": wizard.weight(cat["core"]["paths"]),
            "installed": installed and {"modules": sorted(set(wizard.migrate(installed.get("modules", []), cat))),
                                        "retired": sorted(set(installed.get("modules", [])) & set(cat.get("retired", {}))),
                                        "answers": installed.get("answers", {})},
            "legacy": legacy,
            "tools": {t: bool(shutil.which(t)) for t in sorted(tools)},
            "keys": {k: k in have_keys for k in sorted(keys)},
        }

    def validate(self, body):
        mods = body.get("modules")
        if not isinstance(mods, list) or not all(isinstance(m, str) for m in mods):
            raise ValueError("modules: нужен список id")
        unknown = set(mods) - set(self.catalog["modules"])
        if unknown:
            raise ValueError("неизвестные модули: " + ", ".join(sorted(unknown)))
        answers, raw = {}, body.get("answers") or {}
        if not isinstance(raw, dict):
            raise ValueError("answers: нужен объект")
        for key in ANSWER_KEYS & set(raw):
            if not isinstance(raw[key], str) or len(raw[key]) > 40:
                raise ValueError("answers.%s: короткая строка" % key)
            answers[key] = raw[key]
        vision_step = next(s for s in self.catalog["steps"] if s["kind"] == "vision")
        vision = raw.get("vision") or {}
        if isinstance(vision, dict):
            answers["vision"] = {q["id"]: str(vision.get(q["id"], ""))[:MAX_ANSWER] for q in vision_step["questions"]
                                 if str(vision.get(q["id"], "")).strip()}
        return sorted(set(mods)), answers

    def plan(self, mods):
        """What installing this choice removes from the project (the summary step shows it before Install)."""
        prof = wizard._read_json(self.project / wizard.PROFILE) if (self.project / wizard.PROFILE).is_file() else None
        old, retired, full = wizard.installed_choice(prof, self.catalog)
        plan = wizard.removal_plan(self.project, old | retired, wizard.closure(mods, self.catalog), full, (prof or {}).get("files", {}))
        plan.pop("delete")
        return plan

    def install(self, mods, answers):
        with self.lock:
            if self.started:
                raise ValueError("установка уже запущена")
            self.started = True
        tmp = Path(tempfile.mkdtemp()) / "profile.json"
        tmp.write_text(json.dumps({"modules": mods, "answers": answers}, ensure_ascii=False), encoding="utf-8")
        threading.Thread(target=self._run, args=(tmp,), daemon=True).start()

    def _run(self, profile):
        cmd = ["bash", str(wizard.BASE / "install.sh"), "--profile", str(profile), str(self.project)]
        env = dict(os.environ, NEW_PROJECT_NO_UPDATE="1")
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
        for line in p.stdout:
            line = line.rstrip("\n")
            self.log.append(line)
            print("WIZARD_LOG " + line, flush=True)
        self.code = p.wait()
        self.finished_at = time.time()
        shutil.rmtree(profile.parent, ignore_errors=True)
        print("WIZARD_DONE code=%d" % self.code, flush=True)


def handler_for(wiz):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def authorised(self, query):
            token = self.headers.get("X-Wizard-Token") or (query.get("t") or [""])[0]
            return secrets.compare_digest(token, wiz.token)

        def send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if url.path == "/favicon.ico":
                self.send_response(204)
                return self.end_headers()
            if url.path in STATIC and url.path != "/":
                name, ctype = STATIC[url.path]
                return self.send(200, (UI / name).read_bytes(), ctype)
            if not self.authorised(query):
                return self.send(403, {"error": "нужна ссылка с токеном из вывода визарда"})
            wiz.last_seen = time.time()
            if url.path == "/":
                return self.send(200, (UI / "index.html").read_bytes(), "text/html")
            if url.path == "/api/state":
                return self.send(200, wiz.state())
            if url.path == "/api/log":
                start = int((query.get("from") or ["0"])[0])
                return self.send(200, {"lines": wiz.log[start:], "done": wiz.code is not None, "code": wiz.code})
            return self.send(404, {"error": "нет такого адреса"})

        def do_POST(self):
            url = urlparse(self.path)
            if not self.authorised(parse_qs(url.query)):
                return self.send(403, {"error": "нужна ссылка с токеном"})
            wiz.last_seen = time.time()
            if url.path not in ("/api/apply", "/api/plan"):
                return self.send(404, {"error": "нет такого адреса"})
            length = int(self.headers.get("Content-Length") or 0)
            if length > 64 * 1024:
                return self.send(413, {"error": "слишком большой запрос"})
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
                mods, answers = wiz.validate(body)
                if url.path == "/api/plan":
                    return self.send(200, wiz.plan(mods))
                wiz.install(mods, answers)
            except (ValueError, json.JSONDecodeError) as e:
                return self.send(400, {"error": str(e)})
            return self.send(202, {"ok": True})

    return Handler


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main(argv):
    if not argv or argv[0].startswith("-"):
        sys.exit(__doc__)
    project = Path(argv[0]).expanduser()
    project.mkdir(parents=True, exist_ok=True)
    port = int(argv[argv.index("--port") + 1]) if "--port" in argv else free_port()
    wiz = Wizard(project, wizard.load_catalog())
    server = ThreadingHTTPServer(("127.0.0.1", port), handler_for(wiz))
    url = "http://127.0.0.1:%d/?t=%s" % (port, wiz.token)
    print("WIZARD_PORT %d" % port, flush=True)
    print("WIZARD_URL " + url, flush=True)
    if "--open" in argv or ("--no-open" not in argv and sys.stdout.isatty()):
        webbrowser.open(url)

    def watchdog():
        while True:
            time.sleep(1)
            now = time.time()
            if wiz.finished_at and now - wiz.finished_at > AFTER_DONE:
                break
            if not wiz.started and now - wiz.last_seen > IDLE_LIMIT:
                print("WIZARD_IDLE: 30 минут без действий, визард закрыт; запустите заново", flush=True)
                break
        server.shutdown()

    threading.Thread(target=watchdog, daemon=True).start()
    server.serve_forever()
    sys.exit(0 if wiz.code in (0, None) else wiz.code)


if __name__ == "__main__":
    main(sys.argv[1:])
