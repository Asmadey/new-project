#!/usr/bin/env python3
"""Install the base by profile: only the core and the chosen modules (catalog: wizard/catalog.json).

Usage:
  apply.py copy <project> (--profile FILE | --all | --core) [--dry-run]
                                                              copy the chosen part of template/, never overwriting;
                                                              on a second run with --profile, modules the new profile
                                                              drops are removed (--dry-run: only print what would go)
  apply.py doctor <project>                                   check the installed project: no hook, link or rule
                                                              points at something that is not there
  apply.py rollback <project>                                 undo the last copy: remove what it created, restore what it
                                                              changed or removed (after a failed doctor)
  apply.py finish <project>                                   forget the journal and backups of the last copy (install succeeded)
  apply.py opencode-config <project>                          rebuild opencode.jsonc from .mcp.json (OpenCode chosen)
  apply.py has <project> <module>                             exit 0 if the project's profile has the module
  apply.py modules (--profile FILE | --all | --core)          print the module ids a profile resolves to
  apply.py plain-externals <project>                         plain install (no profile): fetch the third-party skills
                                                              marked "plain" that used to live in template/

A profile is JSON: {"modules": ["manager", ...], "answers": {...}}. The installed project keeps it in
.agents/profile.json together with the hashes of the files generated from it ("generated"), the hashes of every
file the install copied ("files", the manifest removal checks edits against) and the files of removed modules that
were kept because the human edited them ("kept"); upgrade.py reads it.
A project without a profile counts as having every module (installed before profiles existed).
Markers: COPY_OK, REMOVE_* and MACHINE_KEPT (removal), DOCTOR_OK, DOCTOR_FAIL <what>, DOCTOR_NOTE <kept file>,
DOCTOR_FAILED <n>, ROLLBACK_OK.
Standard library only: runs before the project has any environment.
"""
import hashlib, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
TEMPLATE = BASE / "template"
CATALOG = Path(os.environ.get("NEW_PROJECT_CATALOG") or BASE / "wizard" / "catalog.json")
CACHE = Path(os.environ.get("NEW_PROJECT_CACHE") or Path.home() / ".new-project" / "cache")
PROFILE = ".agents/profile.json"
JOURNAL = ".agents/.install-journal.json"
QUEUE = ".agents/setup-queue.md"
SETTINGS, AGENTS_MD, INDEX = ".claude/settings.json", "AGENTS.md", ".agents/skills/INDEX.md"
GENERATED = (SETTINGS, INDEX)  # regenerated on upgrade; AGENTS.md is project state and is rendered only at install
SKIP_NAMES = {".DS_Store", "__pycache__"}
VENDORED_SECTION = "## Замены текста вендорных навыков"


def load_catalog(path=CATALOG):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def matches(rel, pattern):
    return rel.startswith(pattern) if pattern.endswith("/") else rel == pattern


def owner(rel, catalog):
    """'core', a module id, or None for a file nobody claims (an untracked file such as template/.env)."""
    if any(matches(rel, p) for p in catalog["core"]["paths"]):
        return "core"
    for mid, mod in catalog["modules"].items():
        if any(matches(rel, p) for p in mod["paths"]):
            return mid
    return None


def template_files(tpl=TEMPLATE):
    """Every path bootstrap copies: files and symlinks (a link to a folder is one entry), as posix paths."""
    out = []
    for root, dirs, files in os.walk(tpl):
        here = Path(root)
        for d in list(dirs):
            if d in SKIP_NAMES:
                dirs.remove(d)
            elif (here / d).is_symlink():
                dirs.remove(d)
                out.append((here / d).relative_to(tpl).as_posix())
        for f in files:
            if f in SKIP_NAMES or f.endswith(".key"):
                continue
            out.append((here / f).relative_to(tpl).as_posix())
    return sorted(out)


def migrate(mods, catalog):
    """Module ids the catalog retired, replaced by their successors (a profile saved before the change)."""
    gone = catalog.get("retired", {})
    return [gone[m]["replaced_by"] if m in gone else m for m in mods]


def with_retired(catalog, ids):
    """The catalog with these retired modules as if still in it: their skills and queue item can be removed."""
    gone = catalog.get("retired", {})
    extra = {m: dict(gone[m], step="", paths=[]) for m in ids if m in gone}
    return dict(catalog, modules={**catalog["modules"], **extra}) if extra else catalog


def installed_choice(old, catalog):
    """(modules of the saved profile, its retired modules, catalog that still knows them) for the removal plan."""
    old_mods = closure(old.get("modules", []), catalog) if old else set()
    retired = {m for m in (old or {}).get("modules", []) if m in catalog.get("retired", {})}
    return old_mods, retired, with_retired(catalog, retired)


def closure(mods, catalog):
    known = catalog["modules"]
    mods = migrate(mods, catalog)
    unknown = sorted(set(mods) - set(known))
    if unknown:
        raise SystemExit("ОШИБКА: в профиле неизвестные модули: %s" % ", ".join(unknown))
    todo, seen = list(mods), set()
    while todo:
        m = todo.pop()
        if m not in seen:
            seen.add(m)
            todo.extend(known[m].get("requires", []))
    return seen


def resolve(args, catalog, prune=False):
    """--all, --core or --profile FILE -> (set of module ids, answers), with prune=True also whether modules missing
    from the choice are removed: only an explicit profile removes, --core (--no-wizard) and --all never do."""
    if "--all" in args:
        out = set(catalog["modules"]), {}, False
    elif "--core" in args:
        out = set(), {}, False
    elif "--profile" in args:
        i = args.index("--profile")
        data = json.loads(Path(args[i + 1]).read_text(encoding="utf-8"))
        out = closure(data.get("modules", []), catalog), data.get("answers", {}), True
    else:
        raise SystemExit("ОШИБКА: нужен --profile FILE, --all или --core")
    return out if prune else out[:2]


def project_modules(proj, catalog):
    """The project's chosen modules; a project without a profile has them all."""
    p = Path(proj) / PROFILE
    if not p.is_file():
        return set(catalog["modules"])
    return closure(json.loads(p.read_text(encoding="utf-8")).get("modules", []), catalog)


def wanted(rel, mods, catalog):
    who = owner(rel, catalog)
    return who in (None, "core") or who in mods


def keep_rule(text, rules, mods, key):
    """False if text holds a match/anchor whose modules are all unselected."""
    for r in rules:
        if r[key] in text and not set(r["modules"]) & mods:
            return False
    return True


def render_settings(text, catalog, mods):
    data = json.loads(text)
    rules, changed = catalog.get("settings", []), False
    for event, groups in list(data.get("hooks", {}).items()):
        new_groups = []
        for g in groups:
            hooks = [h for h in g.get("hooks", []) if keep_rule(h.get("command", ""), rules, mods, "match")]
            changed |= len(hooks) != len(g.get("hooks", []))
            if hooks:
                new_groups.append(dict(g, hooks=hooks))
        data["hooks"][event] = new_groups
        if not new_groups:
            del data["hooks"][event]
    for kind, items in data.get("permissions", {}).items():
        kept = [i for i in items if keep_rule(i, rules, mods, "match")]
        changed |= len(kept) != len(items)
        data["permissions"][kind] = kept
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n" if changed else text


def render_agents(text, catalog, mods):
    rules = catalog.get("agents_md", [])
    return "".join(line for line in text.splitlines(keepends=True) if keep_rule(line, rules, mods, "anchor"))


def render_index(text, skills):
    out = []
    for line in text.splitlines(keepends=True):
        m = re.match(r"^\| `([\w-]+)` \|", line)
        if m and m.group(1) not in skills:
            continue
        out.append(line)
    return "".join(out)


def installed_skills(files):
    return {m.group(1) for rel in files for m in [re.match(r"^\.agents/skills/([^/]+)/", rel)] if m}


def render(rel, data, catalog, mods, files):
    """Content of a generated file for this choice of modules (bytes in, bytes out)."""
    if rel == SETTINGS:
        return render_settings(data.decode("utf-8"), catalog, mods).encode("utf-8")
    if rel == AGENTS_MD:
        return render_agents(data.decode("utf-8"), catalog, mods).encode("utf-8")
    if rel == INDEX:
        return render_index(data.decode("utf-8"), installed_skills(files)).encode("utf-8")
    return data


def blob_sha(data):
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def upgrade_view(proj, catalog=None):
    """For upgrade.py: (paths it must not add, {generated path: rendered bytes}, hashes generated at install).
    None when the project has no profile (then it has every module and nothing is rendered)."""
    if not (Path(proj) / PROFILE).is_file():
        return None
    catalog = catalog or load_catalog()
    mods = project_modules(proj, catalog)
    prof = json.loads((Path(proj) / PROFILE).read_text(encoding="utf-8"))
    files = [r for r in template_files() if wanted(r, mods, catalog)]
    excluded = {r for r in template_files() if not wanted(r, mods, catalog)}
    index_files = files + kept_skill_marks(prof.get("kept", []))
    rendered = {rel: render(rel, (TEMPLATE / rel).read_bytes(), catalog, mods, index_files) for rel in GENERATED}
    return excluded, rendered, prof.get("generated", {})


def kept_skill_marks(kept):
    """Skill folders of removed modules kept because the human edited them still count as installed skills
    (their INDEX.md row stays): one SKILL.md path per folder, for installed_skills()."""
    return [k["path"] + "SKILL.md" for k in kept if re.match(r"^\.agents/skills/[^/]+/$", k["path"])]


def remember_generated(proj, rel, data):
    p = Path(proj) / PROFILE
    prof = json.loads(p.read_text(encoding="utf-8"))
    prof.setdefault("generated", {})[rel] = blob_sha(data)
    p.write_text(json.dumps(prof, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def frontmatter_description(skill_md):
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        return ""
    head, desc, on = text[3:text.find("\n---", 3)], [], False
    for line in head.splitlines():
        if line.startswith("description:"):
            on, rest = True, line[len("description:"):].strip()
            desc.append("" if rest in (">", ">-", "|", "|-") else rest.strip("\"'"))
        elif on and line.startswith((" ", "\t")):
            desc.append(line.strip())
        elif on:
            break
    return " ".join(d for d in desc if d)


def weight(paths, tpl=TEMPLATE):
    """Approximate tokens the descriptions of these skills add to every session (about 4 characters a token)."""
    total = 0
    for p in paths:
        m = re.match(r"^\.agents/skills/([^/]+)/$", p)
        if m and (tpl / p / "SKILL.md").is_file():
            total += len(frontmatter_description(tpl / p / "SKILL.md")) // 4
    return total


def module_weight(mod):
    return weight(mod["paths"]) + sum(e.get("weight", 0) for e in mod.get("external", []))


def tree_digest(folder):
    """sha256 over every file of a folder (relative path + content hash), the identity an audit vouches for."""
    h = hashlib.sha256()
    for p in sorted(x for x in Path(folder).rglob("*") if x.is_file()):
        h.update(p.relative_to(folder).as_posix().encode() + b"\0" + hashlib.sha256(p.read_bytes()).hexdigest().encode() + b"\n")
    return "sha256:" + h.hexdigest()


def cache_root(ext):
    slug = re.sub(r"[^\w.-]+", "_", ext["repo"].rstrip("/").split("://")[-1])
    return CACHE / "skills" / slug / ext["commit"]


def fetch_external(ext):
    """The audited folder of an external skill, from the cache or fetched at the pinned commit. Only that
    folder is downloaded: one partial git store per repository (no file contents until asked) serves all its
    skills and commits. Refuses when the content is not the one the audit saw: its digest is in the catalog."""
    dest = cache_root(ext) / ext["path"]
    if not (dest.is_dir() and tree_digest(dest) == ext["digest"]):
        store = CACHE / "git" / cache_root(ext).parent.name
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        git = lambda *a: subprocess.run(["git", "--git-dir", str(store), *a], check=True, capture_output=True, text=True, env=env)
        try:
            if not (store / "HEAD").exists():
                store.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(["git", "init", "-q", "--bare", str(store)], check=True, capture_output=True, env=env)
                git("remote", "add", "origin", ext["repo"])
                git("config", "remote.origin.promisor", "true")
                git("config", "remote.origin.partialclonefilter", "blob:none")
            if subprocess.run(["git", "--git-dir", str(store), "cat-file", "-e", ext["commit"] + "^{commit}"],
                              capture_output=True, env=env).returncode:
                git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", ext["commit"])
            with tempfile.TemporaryDirectory() as tmp:
                # git archive applies the commit's own .gitattributes (eol and the like), whatever the local checkout
                # settings, so the folder is byte-for-byte what a full clone of that commit shows
                archive = subprocess.run(["git", "--git-dir", str(store), "archive", "--format=tar", ext["commit"], "--", ext["path"]],
                                         check=True, capture_output=True, env=env).stdout
                subprocess.run(["tar", "-xf", "-", "-C", tmp], input=archive, check=True, capture_output=True)
                if dest.exists():
                    shutil.rmtree(dest)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(Path(tmp) / ext["path"], dest, symlinks=True)
        except subprocess.CalledProcessError as e:
            raise SystemExit("ОШИБКА: не скачался навык %s (%s@%s): %s" % (ext["name"], ext["repo"], ext["commit"][:12], (e.stderr or "").strip()[:200]))
    got = tree_digest(dest) if dest.is_dir() else "нет папки " + ext["path"]
    if got != ext["digest"]:
        raise SystemExit("ОШИБКА: навык %s на коммите %s не совпадает с проверенным (отпечаток %s, ждали %s): не ставлю"
                         % (ext["name"], ext["commit"][:12], got[:23], ext["digest"][:23]))
    return dest


def merge_mcp(proj, servers):
    """Add the chosen modules' MCP servers to .mcp.json; an entry with the same name is left as it is."""
    path = proj / ".mcp.json"
    created = not path.exists()
    cfg = {} if created else json.loads(path.read_text(encoding="utf-8"))
    have = cfg.setdefault("mcpServers", {})
    added = [n for n in servers if n not in have]
    for n in added:
        have[n] = servers[n]
    if added:
        path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("MCP_OK: в .mcp.json добавлены " + ", ".join(added))
    return created and bool(added)


def header_env(helper):
    """The key a Claude Code headersHelper reads, for agents that take static headers with {env:NAME}."""
    m = re.search(r"mcp_headers\.py\s+([A-Z][A-Z0-9_]*)", helper or "")
    if m:
        return m.group(1)
    return "CONTEXT7_API_KEY" if "context7_headers.py" in (helper or "") else None


def opencode_text(proj):
    """opencode.jsonc from the project's .mcp.json (one source of MCP servers). OpenCode takes static
    headers, so a key goes in as {env:NAME}: it is read from the environment (Automic Vault, the shell), never
    written into the file. NOTES.md is loaded as instructions in place of the SessionStart hook.
    -> (text, names of the servers)"""
    proj = Path(proj)
    try:
        servers = json.loads((proj / ".mcp.json").read_text(encoding="utf-8")).get("mcpServers", {})
    except (OSError, ValueError):
        servers = {}
    out = {}
    for name, s in servers.items():
        if s.get("command"):
            entry = {"type": "local", "command": [s["command"], *s.get("args", [])]}
            if s.get("env"):
                entry["environment"] = s["env"]
        elif s.get("url"):
            entry = {"type": "remote", "url": s["url"]}
            key = header_env(s.get("headersHelper"))
            headers = dict(s.get("headers", {}))
            if key:
                headers["Authorization"] = "Bearer {env:%s}" % key
            if headers:
                entry["headers"] = headers
        else:
            continue
        out[name] = entry
    cfg = {"instructions": ["NOTES.md"], "mcp": {"servers": out}}
    header = "// Generated by the new.project installer from .mcp.json (wizard/apply.py opencode-config); keys come from\n" \
             "// the environment through {env:NAME} (Automic Vault or your shell), never from this file.\n"
    return header + json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", list(out)


def opencode_config(proj):
    text, out = opencode_text(proj)
    (Path(proj) / "opencode.jsonc").write_text(text, encoding="utf-8")
    print("OPENCODE_OK: opencode.jsonc (MCP: %s)" % (", ".join(out) or "нет"))


def merge_agents_md(proj, catalog, old_mods, mods):
    """Add the AGENTS.md lines of newly chosen modules to the project's own AGENTS.md, each after the line that
    precedes it in the template. The file is project state, so nothing else in it changes."""
    path = proj / AGENTS_MD
    if not path.is_file():
        return 0
    tpl = (TEMPLATE / AGENTS_MD).read_text(encoding="utf-8")
    before = set(render_agents(tpl, catalog, old_mods).splitlines(keepends=True))
    wanted_lines = render_agents(tpl, catalog, mods).splitlines(keepends=True)
    mine, added = path.read_text(encoding="utf-8").splitlines(keepends=True), 0
    for i, line in enumerate(wanted_lines):
        if line in before or line in mine:
            continue
        prev = wanted_lines[i - 1] if i else None
        at = mine.index(prev) + 1 if prev in mine else len(mine)
        mine.insert(at, line)
        added += 1
    if added:
        path.write_text("".join(mine), encoding="utf-8")
    return added


def fill_vision(proj, answers, catalog):
    """Write the human's answers from the wizard form into VISION.md, only while the file is still the template."""
    vision = answers.get("vision") or {}
    path = proj / "VISION.md"
    if not isinstance(vision, dict) or not any(str(v).strip() for v in vision.values()) or not path.is_file():
        return False
    if path.read_bytes() != (TEMPLATE / "VISION.md").read_bytes():
        print("VISION_KEPT: VISION.md уже правили, ответы визарда записаны только в .agents/profile.json")
        return False
    text = path.read_text(encoding="utf-8")
    step = next(s for s in catalog["steps"] if s["kind"] == "vision")
    for q in step["questions"]:
        answer = str(vision.get(q["id"], "")).strip()
        if answer:
            text = re.sub(re.escape(q["section"]) + r"\n\s*?(?=\n## |\Z)", lambda _m: q["section"] + "\n" + answer + "\n", text, count=1)
    path.write_text(text, encoding="utf-8")
    print("VISION_OK: ответы записаны в VISION.md")
    return True


PLANNING = ".agents/planning.json"
PLANNING_SECTION = "## Каркас планирования"
_DOCS = (("spec", "спецификация"), ("roadmap", "вехи"), ("plans", "планы задач"), ("progress", "журнал"))
_STEPS = (("add", "завести задачу"), ("next", "следующая"), ("start", "взял"), ("review", "на ревью"), ("done", "готово"))


def planning_contract(catalog, choice):
    """The planning contract of a framework: the built-in one is template/.agents/planning.json, another option of
    the planning step overrides its keys ("contract")."""
    base = json.loads((TEMPLATE / PLANNING).read_text(encoding="utf-8"))
    step = next((s for s in catalog["steps"] if s.get("answer") == "planning"), {})
    opt = next((o for o in step.get("options", []) if o["id"] == choice), {})
    return dict(base, **opt.get("contract", {}))


def planning_section(contract):
    """The AGENTS.md section the contract generates: where the spec, backlog and plans live and the commands."""
    code = lambda v: "`%s`" % v
    lines = [PLANNING_SECTION,
             "Записан визардом установки из контракта `.agents/planning.json` (каркас `%s`): ворота, `/kickoff`, `/next` и `/ship` "
             "берут пути и команды оттуда. Выше и в навыках названы значения встроенного каркаса; при другом главнее контракт." % contract["framework"]]
    docs = ["%s %s" % (label, code(contract[k])) for k, label in _DOCS if contract.get(k)]
    if docs:
        lines.append("- Документы: " + ", ".join(docs) + ".")
    if contract.get("backlog"):
        steps = ["%s %s" % (label, code(contract[k])) for k, label in _STEPS if contract.get(k)]
        lines.append("- Бэклог %s; %s." % (code(contract["backlog"]), "; ".join(steps)))
    lines.append("- Ворота проверяют бэклог: %s." % code(contract["validate"]) if contract.get("validate") else "- Бэклог ворота не проверяют.")
    lines += ["- " + r for r in contract.get("rules", [])]
    return "\n".join(lines) + "\n\n"


def _find_section(text):
    m = re.search(r"^%s\n.*?(?=^## |\Z)" % re.escape(PLANNING_SECTION), text, re.M | re.S)
    return m


def apply_planning(proj, catalog, choice, old_choice, agents_md=True):
    """Write the chosen framework's contract to .agents/planning.json and its section to AGENTS.md. A file or section
    that is neither the template nor what the previous answer generated was edited by hand and is left alone; an
    AGENTS.md the project had before the base (agents_md False) is not touched."""
    new = planning_contract(catalog, choice)
    known = [planning_contract(catalog, c) for c in {old_choice or "builtin", "builtin"}]
    path = proj / PLANNING
    if path.is_file():
        try:
            have = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            have = None
        if have != new:
            data = json.dumps(new, indent=2, ensure_ascii=False) + "\n"
            if have in known:
                path.write_text(data, encoding="utf-8")
                print("PLANNING_OK: %s, каркас %s" % (PLANNING, new["framework"]))
            else:
                Path(str(path) + ".wizard-new").write_text(data, encoding="utf-8")
                print("PLANNING_KEPT: %s правлен вручную; контракт каркаса %s рядом: %s.wizard-new" % (PLANNING, new["framework"], PLANNING))
                return
    agents = proj / AGENTS_MD
    if not agents_md or not agents.is_file():
        return
    text = agents.read_text(encoding="utf-8")
    m, section = _find_section(text), planning_section(new)
    if m and m.group(0) == section:
        return
    if m and m.group(0) not in [planning_section(c) for c in known]:
        print("PLANNING_KEPT: раздел «Каркас планирования» в AGENTS.md правлен вручную; сверить его с %s" % PLANNING)
        return
    if m:
        text = text[:m.start()] + section + text[m.end():]
    else:  # installed before the section existed: it goes before the overrides of vendored skills
        at = text.find(VENDORED_SECTION)
        text = text[:at] + section + text[at:] if at >= 0 else text.rstrip("\n") + "\n\n" + section
    agents.write_text(text, encoding="utf-8")
    print("PLANNING_AGENTS_OK: раздел «Каркас планирования» в AGENTS.md, каркас %s" % new["framework"])


HARNESS_CONFIG = "harness/harness.config.json"


def apply_gate(proj, catalog, mods):
    """Turn on the gate rungs of the chosen modules ("gate": {rung: command}) in harness/harness.config.json. Only an
    empty or missing rung is filled: a command the project set itself stays."""
    want = {}
    for m in sorted(mods):
        want.update(catalog["modules"][m].get("gate", {}))
    path = proj / HARNESS_CONFIG
    if not want or not path.is_file():
        return
    try:
        cfg = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        print("GATE_KEPT: %s не JSON, ступени %s не вписаны" % (HARNESS_CONFIG, ", ".join(want)))
        return
    added = [k for k, v in want.items() if not str(cfg.get(k, "")).strip()]
    if added:
        cfg.update({k: want[k] for k in added})
        path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("GATE_OK: в %s включены ступени %s" % (HARNESS_CONFIG, ", ".join(added)))


def option_title(catalog, answer_key, value):
    for step in catalog["steps"]:
        if step.get("answer") == answer_key:
            for opt in step.get("options", []):
                if opt["id"] == value:
                    return opt["title"]
    return value


def write_queue(proj, answers, catalog, vision_written, mods=()):
    """.agents/setup-queue.md: what the first agent session (/kickoff) has to do with the wizard's answers."""
    known, todo = queue_items(answers, catalog, vision_written, mods)
    if not todo:
        return
    lines = ["# Очередь первой сессии", "",
             "> Записал визард установки (`/start`). `/kickoff` выполняет открытые пункты первыми, отмечает их [x]",
             "> и удаляет файл, когда открытых не осталось.", "", "## Ответы визарда"]
    lines += ["- " + k for k in known] + ["", "## Сделать"] + ["- [ ] " + t for t in todo]
    (proj / QUEUE).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("QUEUE_OK: %s (%d пунктов для /kickoff)" % (QUEUE, len(todo)))


def queue_items(answers, catalog, vision_written, mods=()):
    """(answers to state, items to do) of the setup queue for this choice."""
    known, todo = [], []
    if answers.get("harness"):
        known.append("Harness: " + option_title(catalog, "harness", answers["harness"]))
    if answers.get("ui"):
        known.append("Интерфейс: " + ("есть" if answers["ui"] == "yes" else "нет"))
    if answers.get("ui") == "yes" and answers.get("stack"):
        known.append("Стек интерфейса: " + option_title(catalog, "stack", answers["stack"]))
        if answers["stack"] == "help":
            todo.append("Стек не выбран: подобрать его в фазе 4 `/kickoff` (`plan-architecture`), затем повторить `/start`, чтобы добавить навыки стека.")
        else:
            todo.append("В фазе 4 `/kickoff` исходить из стека «%s» и записать его в `ARCHITECTURE.md`." % option_title(catalog, "stack", answers["stack"]))
    if answers.get("planning"):
        known.append("Каркас планирования: " + option_title(catalog, "planning", answers["planning"]))
    if answers.get("planning") == "openspec":
        todo.append("OpenSpec: каркас записан в `.agents/planning.json` и раздел «Каркас планирования» `AGENTS.md`, навыки `openspec-*` уже в `.agents/skills`. `node --version` (нужен ≥ 22.20); с «да» человека `npm install -g --ignore-scripts @fission-ai/openspec@2.2.0`, `openspec --version` = 2.2.0, `openspec config set telemetry.enabled false`, затем в корне проекта `OPENSPEC_TELEMETRY=0 openspec init --tools none` (создаёт `openspec/specs`, `openspec/changes`, `openspec/config.yaml`; навыки не пишет, они уже стоят). Ворота проверяют бэклог `openspec validate`: в CI поставить тот же CLI той же версии. Фазу 6 `/kickoff` вести по разделу каркаса в `AGENTS.md`.")
    if "egm" in mods:
        todo.append("EGM (плагин Claude Code, тег v0.1.1, коммит dea7761de06ce5b51c177ebb9bba0469f24af5a4): с «да» человека `git clone --depth 1 --branch v0.1.1 https://github.com/google/elephant-goldfish-model ~/.new-project/plugins/egm`, `git -C ~/.new-project/plugins/egm rev-parse HEAD` должен дать этот коммит (иначе удалить папку и не ставить), затем `claude plugin marketplace add ~/.new-project/plugins/egm --scope local` и `claude plugin install egm@egm --scope local`, перезапуск сессии. Скрипты и тесты репозитория не запускать.")
    if "tokeneconomizer" in mods:
        te, commit = "~/.new-project/plugins/tokeneconomizer", catalog["modules"]["tokeneconomizer"]["plugin"]["commit"]
        item = ("TokenEconomizer (эксп., плагин на машину, коммит %s): с «да» человека `git clone https://github.com/microsoft/TokenEconomizer %s`, "
                "`git -C %s checkout --detach %s`, `git -C %s rev-parse HEAD` должен дать этот коммит (иначе удалить папку и не ставить); клон не удалять, плагин работает из него. " % (commit, te, te, commit, te))
        if answers.get("harness") == "pi":
            item += "Pi (`pi --version`, проверен 1.2.0–1.5.2): `pi install %s`, в новой сессии `/te status`. " % te
        else:
            item += ("Claude Code (`claude --version`, проверен 2.1.300–2.1.329): `claude plugin marketplace add %s` и `claude plugin install tokeneconomizer@tokeneconomizer`, "
                     "перезапуск сессии, `/tokeneconomizer:status`, один раз `/tokeneconomizer:toolprune refresh-catalog`. " % te)
        item += ("Состояние в `~/.tokeneconomizer` общее для всех агентов: если плагин уже стоит в другом агенте (Codex), его не трогать. Скрипты и тесты репозитория не запускать. "
                 "Сказать человеку: экспериментальный; судья и предлагатель вызывают haiku через его CLI и тратят подписку; micro-skills оставить в `envfacts` (без платных вызовов); "
                 "loop guard пересекается со Stop-хуком `unlazy`, micro-skills — с навыком `refine`.")
        todo.append(item)
    if "plannotator" in mods:
        todo.append("Plannotator: бинарь ставится на машину, не в проект; навык `plannotator-annotate` написан под 0.29.7. `plannotator --version`; нет: с «да» человека `gh release download v0.29.7 -R backnotprop/plannotator -p 'plannotator-<darwin|linux>-<arm64|x64>' -p 'plannotator-<darwin|linux>-<arm64|x64>.sha256'`, `shasum -a 256` бинаря совпадает с первым словом `.sha256`, `gh attestation verify plannotator-<платформа> -R backnotprop/plannotator`, затем `install -m 755 plannotator-<платформа> ~/.local/bin/plannotator`. Установщик с сайта и плагин с хуками на plan mode не ставить. В окружение агента `PLANNOTATOR_SHARE=disabled NO_ANON_PING=1 PLANNOTATOR_JINA=0`: планы не уходят на plannotator.ai, без пинга и Jina.")
    if "crewai" in mods:
        todo.append("CrewAI: проверить `python3 --version` (нужен 3.10–3.13) и `uv`; с «да» человека `uv tool install crewai`, затем `crewai version`, `CREWAI_DMN=true crewai create` (флаги сверять с `crewai create --help`), осмотреть созданные файлы, `crewai install`. Ключ LLM-провайдера — через Automic Vault, не в код. Навыки CrewAI уже в `.agents/skills`.")
    if "oxlint" in mods:
        todo.append("Oxlint (пресет Cloudflare): в фазе 5 `/kickoff`, когда пресет js-ts поставил Oxlint, `node --version` (нужен 22.18+ на линии 22 или 24+) и версия `oxlint` в lockfile (нужна 1.94.0+; старее — с «да» человека `npm install --save-dev --save-exact --ignore-scripts oxlint@1.96.0`). С «да» человека `npm install --save-dev --save-exact --ignore-scripts @cloudflare/oxlint-config@0.2.0 tsrs@7.1.0-beta.tsrs6` (tsrs — проверка типов для правил, бинарь приходит пакетом платформы, без скриптов; версии сверить `/stack-check`) и запись TD о новой зависимости. "
                    "Затем `oxlint.config.ts` в корне: `import cloudflare from '@cloudflare/oxlint-config'; import { defineConfig } from 'oxlint'; export default defineConfig({ extends: [cloudflare], env: cloudflare.env, ignorePatterns: [...cloudflare.ignorePatterns, <пути из .oxlintrc.json пресета>] });`, а `.oxlintrc.json` удалить: конфиг один. "
                    "Статическая ступень ворот (`oxlint --deny-warnings .`) подхватит его сама; проверку типов `tsc` в воротах оставить. В проекте с кодом правила включать по навыку `migrate-oxlint-config`: проходящая база, затем одно правило на коммит.")
    if "playwright" in mods:
        todo.append("E2E: в фазе 5 `/kickoff` с «да» человека по навыку `e2e-playwright`: `npm install --save-dev --save-exact --ignore-scripts @playwright/test@1.65.1 @axe-core/playwright@4.14.1` (версии сверить `/stack-check`), `npx --no-install playwright install chromium`, `playwright.config.ts` с видео и трассой; ступень `e2e` в `harness/harness.config.json` вписать, когда есть первый тест.")
    if "bombadil" in mods:
        todo.append("Bombadil: с «да» человека `npm install --save-dev --save-exact --ignore-scripts @antithesishq/bombadil@0.8.0` и запись TD о новой зависимости; запускать по навыку `bombadil`, когда приложение поднимается локально.")
    if "agent_desktop" in mods:
        todo.append("agent-desktop: CLI ставится на машину, не в проект; навыки написаны под 1.3.1. `agent-desktop --version`; нет или старше: с «да» человека `brew install agent-desktop` или архив релиза (`gh release download v1.3.1 -R vercel-labs/agent-desktop -p 'agent-desktop-v1.3.1-<платформа>.tar.gz' -p checksums.txt`, затем `shasum -a 256 -c --ignore-missing checksums.txt`). npm-пакет не ставить: он скачивает бинарник скриптом установки. Затем `agent-desktop permissions --guide` (Универсальный доступ).")
    if "scanners" in mods:
        todo.append("Сканеры ворот (ступени `secrets` и `deps` уже вписаны в `harness/harness.config.json`; пока программы нет, ворота пишут `SECRETS_SKIPPED`/`DEPS_SKIPPED`). Ставятся на машину, не в проект: `gitleaks version` (нужна 8.30.1) и `osv-scanner --version` (2.7.1); нет: с «да» человека `brew install gitleaks osv-scanner` (бутылки Homebrew сверяются по SHA-256; версию проверить после установки) или релизы: `gh release download v8.30.1 -R gitleaks/gitleaks -p 'gitleaks_8.30.1_<darwin|linux>_<arm64|x64>.tar.gz' -p gitleaks_8.30.1_checksums.txt` и `gh release download v2.7.1 -R google/osv-scanner -p 'osv-scanner_<darwin|linux>_<arm64|amd64>' -p osv-scanner_SHA256SUMS`, затем `shasum -a 256 -c --ignore-missing <файл сумм>`, `tar -xzf` архива gitleaks и `install -m 755 <бинарь> ~/.local/bin/`. Затем `python3 harness/ci.py` должен показать `SECRETS_OK` и `DEPS_OK`; находку gitleaks разобрать (ключ перевыпустить, ложное срабатывание в `.gitleaksignore` по fingerprint), уязвимость, которую нельзя исправить сразу, отложить в `osv-scanner.toml` (`[[IgnoredVulns]]` с `id`, `ignoreUntil`, `reason`).")
    if "cyber_skills" in mods:
        todo.append("Cybersecurity-навыки (`securing-github-actions-workflows`, `securing-agentic-ai-tool-invocation`, `detecting-indirect-prompt-injection`) уже в `.agents/skills`. Python-пакеты из их текста (`llm-guard`, `transformers`, `nemoguardrails`, `jsonschema`, `pyyaml`) не ставить без «да» человека; с «да» — точной версией в окружение проекта (`uv add --dev <пакет>==<версия>`) и запись TD о новой зависимости.")
    if "before_and_after" in mods:
        todo.append("agent-browser (для навыка `before-and-after`): CLI ставится на машину, не в проект. `agent-browser --version`; нет: с «да» человека `brew install agent-browser` (бутылка 0.45.0 со сверкой SHA-256 у Homebrew) или бинарь релиза: `gh release download v0.45.0 -R vercel-labs/agent-browser -p 'agent-browser-<darwin|linux>-<arm64|x64>'`, `shasum -a 256` должен совпасть с `digest` ассета в `gh release view v0.45.0 -R vercel-labs/agent-browser --json assets`, затем `install -m 755 agent-browser-<платформа> ~/.local/bin/agent-browser`. npm-пакет не ставить: он скачивает бинарь скриптом установки. `agent-browser install` скачивает Chrome for Testing — тоже только с «да». Навык написан под 0.35–0.36: перед первой записью сверить `agent-browser skills get core --full`.")
    if "openrig" in mods:
        todo.append("OpenRig: перед `rig setup` и первым запуском команды показать человеку, что изменится (глобальные `~/.claude.json`, `~/.codex/config.toml`, `~/.tmux.conf`, `.claude/settings.local.json` и блок в `AGENTS.md` проекта; агенты ядра с широкими правами, Codex в `danger-full-access`) и получить его «да»; дальше по навыку `rigs`. CLI: `npm i -g @openrig/cli@0.7.22` тоже только с «да».")
    if "superagent" in mods:
        todo.append("DeepSeek Superagent (прототип): ставится на машину, не в проект. С «да» человека: отдельный GitHub-аккаунт агента; `git clone https://github.com/deepseek-ai/dsh-superagent-prototype`, `pnpm install && pnpm build`, профиль `dsh superagent --from-default-profile web --dump-config`, `dsh plugin --profile superagent add \"link:$PWD\"`, затем настройка по его `SETUP.md`. Предупредить: исполнители работают с полным доступом (`danger-full-access`); повторный `--from-default-profile` стирает `cordis.patch.yml` профиля.")
    if "firstmate" in mods:
        todo.append("firstmate: команда `/firstmate` проверит его установку и даст строку для передачи проекта; проект должен быть на GitHub.")
    if "dsh" in mods:
        todo.append("DeepSeek Harness: один раз поставить мост хуков в профиль `dsh plugin --profile <профиль> add --ignore-scripts @deepseek-ai/dsh-hooks-claude-code@0.2.2-rc.5 @deepseek-ai/dsh-hook-protocol@0.2.2-rc.5`, запускать DSH из корня проекта с `--patch .dsh/cordis.patch.yml`. MCP-серверы из `.mcp.json` DSH не читает: добавить их в настройках профиля, ключи как `${credential:ИМЯ}`.")
    if "opencode" in mods:
        todo.append("OpenCode: ключи MCP-серверов он берёт из окружения (`{env:ИМЯ}` в `opencode.jsonc`); запускать `opencode` через `bb vault run --key ИМЯ -- opencode` или с ключами в окружении. Встроенный `/init` здесь заменён заглушкой: `AGENTS.md` не перезаписывается.")
    if "pi" in mods:
        todo.append("Pi: открыть проект в Pi и выполнить `/trust`, иначе Pi не загрузит расширение с хуками базы (`.pi/extensions/claude-hooks.ts`) и навыки проекта.")
    if vision_written:
        todo.append("Фаза 0 `/kickoff`: `VISION.md` заполнен в визарде; показать его человеку и получить подтверждение.")
    return known, todo


BACKUP = ".agents/.install-backup"
MCP_JSON, OPENCODE, PI_MCP = ".mcp.json", "opencode.jsonc", ".pi/mcp.json"
# Files a second run may change in place: saved before it starts, put back by rollback.
MUTABLE = (SETTINGS, AGENTS_MD, INDEX, PROFILE, QUEUE, MCP_JSON, PLANNING, HARNESS_CONFIG, OPENCODE, "VISION.md",
           SETTINGS + ".wizard-new", INDEX + ".wizard-new")
SKILL_DIR = re.compile(r"^(\.agents/skills/[^/]+/)")
# MCP entries install.sh writes for these modules (context7_init, ytkb_init); the earlier context7 entry counts too.
INSTALLER_MCP = {
    "context7": {"context7": [
        {"type": "http", "url": "https://mcp.context7.com/mcp", "headersHelper": "python3 .agents/scripts/context7_headers.py"},
        {"type": "http", "url": "https://mcp.context7.com/mcp", "headers": {"Authorization": "Bearer ${CONTEXT7_API_KEY}"}}]},
    "ytkb": {"yt-ai-kb": [
        {"type": "http", "url": "https://piramiza.com/mcp/yt-ai-kb", "headersHelper": "python3 .agents/scripts/mcp_headers.py YT_AI_KB_API_KEY"}]},
}


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def module_mcp(mid, catalog):
    """{server name: [entries the base writes for it]} of a module."""
    out = {n: [e] for n, e in catalog["modules"][mid].get("mcp", {}).items()}
    out.update(INSTALLER_MCP.get(mid, {}))
    return out


def _pristine(proj, rel, manifest):
    """True when the project's file is what the base put there: the hash the install recorded, or the template's
    current content (a project installed before the manifest, or brought up to date by upgrade.py)."""
    p, src = proj / rel, TEMPLATE / rel
    if p.is_symlink():
        return src.is_symlink() and os.readlink(p) == os.readlink(src)
    if not p.is_file():
        return False
    sha = blob_sha(p.read_bytes())
    return sha == manifest.get(rel) or (src.is_file() and not src.is_symlink() and sha == blob_sha(src.read_bytes()))


def _settings_items(text):
    data = json.loads(text)
    items = {h.get("command", "") for groups in data.get("hooks", {}).values() for g in groups for h in g.get("hooks", [])}
    return items | {i for kind in data.get("permissions", {}).values() for i in kind}


def removal_plan(proj, old_mods, mods, catalog, manifest):
    """What re-applying a smaller choice takes out of the project, computed from the same ownership the catalog test
    checks (one owner per file). Nothing a still-chosen module or the core owns is listed. A file whose content is
    neither the recorded hash nor the template's is the human's: it stays (with the whole skill folder it is in).
    Global programs are never removed: "machine" holds the hint to remove them by hand."""
    proj, gone = Path(proj), sorted(set(old_mods) - set(mods))
    plan = {"modules": gone, "titles": {m: catalog["modules"][m]["title"] for m in gone}, "delete": [], "paths": [],
            "kept": [], "mcp": [], "gate": [], "settings": [], "agents": 0, "queue": 0, "machine": []}
    if not gone:
        return plan
    units = {}  # skill folder or single file -> [(path, module, pristine)]

    def add(unit, rel, mid, ok):
        units.setdefault(unit, []).append((rel, mid, ok))

    for rel in template_files():
        mid = owner(rel, catalog)
        if mid in gone and ((proj / rel).exists() or (proj / rel).is_symlink()):
            m = SKILL_DIR.match(rel)
            add(m.group(1) if m else rel, rel, mid, _pristine(proj, rel, manifest))
    still = {e["name"] for m in mods for e in catalog["modules"][m].get("external", [])}
    for mid in gone:
        for ext in catalog["modules"][mid].get("external", []):
            folder = proj / ".agents/skills" / ext["name"]
            if ext["name"] in still or folder.is_symlink() or not folder.is_dir():
                continue
            whole = tree_digest(folder) == ext["digest"]
            for f in sorted(x for x in folder.rglob("*") if x.is_file() or x.is_symlink()):
                rel = f.relative_to(proj).as_posix()
                add(".agents/skills/%s/" % ext["name"], rel, mid,
                    whole or (not f.is_symlink() and blob_sha(f.read_bytes()) == manifest.get(rel)))
    if "pi" in gone and (proj / PI_MCP).is_symlink():
        add(PI_MCP, PI_MCP, "pi", os.readlink(proj / PI_MCP) == "../.mcp.json")
    if "opencode" in gone and (proj / OPENCODE).is_file():
        add(OPENCODE, OPENCODE, "opencode", (proj / OPENCODE).read_text(encoding="utf-8") == opencode_text(proj)[0])
    for unit, items in sorted(units.items()):
        listed = {rel for rel, _, _ in items}
        edited = [rel for rel, _, ok in items if not ok]
        if unit.endswith("/"):  # a skill goes whole or stays whole: half a skill is broken for every agent
            edited += sorted(x.relative_to(proj).as_posix() for x in (proj / unit).rglob("*")
                             if (x.is_file() or x.is_symlink()) and x.relative_to(proj).as_posix() not in listed)
        if edited:
            more = " и ещё %d" % (len(edited) - 3) if len(edited) > 3 else ""
            plan["kept"].append({"path": unit, "module": items[0][1],
                                 "why": "правлено вручную: " + ", ".join(edited[:3]) + more})
        else:
            plan["delete"] += sorted(listed)
            plan["paths"].append(unit + (" (файлов: %d)" % len(listed) if unit.endswith("/") else ""))
    have = (_read_json(proj / MCP_JSON) or {}).get("mcpServers", {})
    keep = {n for m in mods for n in module_mcp(m, catalog)}
    for mid in gone:
        for name, entries in module_mcp(mid, catalog).items():
            if name in keep or name not in have or name in plan["mcp"]:
                continue
            if have[name] in entries:
                plan["mcp"].append(name)
            else:
                plan["kept"].append({"path": "%s: %s" % (MCP_JSON, name), "module": mid, "why": "запись правлена вручную"})
    cfg = _read_json(proj / HARNESS_CONFIG) or {}
    rungs = {k for m in mods for k in catalog["modules"][m].get("gate", {})}
    for mid in gone:
        for rung, cmd in catalog["modules"][mid].get("gate", {}).items():
            if rung in rungs or not str(cfg.get(rung, "")).strip():
                continue
            if cfg[rung] == cmd:
                plan["gate"].append(rung)
            else:
                plan["kept"].append({"path": "%s: %s" % (HARNESS_CONFIG, rung), "module": mid, "why": "команда ступени своя"})
    try:
        text = (proj / SETTINGS).read_text(encoding="utf-8")
        plan["settings"] = sorted(_settings_items(text) - _settings_items(render_settings(text, catalog, set(mods))))
    except (OSError, ValueError):
        pass
    mine = (proj / AGENTS_MD).read_text(encoding="utf-8").splitlines(keepends=True) if (proj / AGENTS_MD).is_file() else []
    plan["agents"] = sum(1 for line in _agents_gone(catalog, old_mods, mods) if line in mine)
    plan["machine"] = [{"module": m, "title": catalog["modules"][m]["title"], "hint": catalog["modules"][m]["uninstall"]}
                       for m in gone if catalog["modules"][m].get("uninstall")]
    return plan


def _agents_gone(catalog, old_mods, mods):
    tpl = (TEMPLATE / AGENTS_MD).read_text(encoding="utf-8")
    now = set(render_agents(tpl, catalog, set(mods)).splitlines(keepends=True))
    return [line for line in render_agents(tpl, catalog, set(old_mods)).splitlines(keepends=True) if line not in now]


def print_plan(plan):
    if not plan["modules"]:
        return
    print("REMOVE_MODULES " + ", ".join(plan["modules"]))
    for p in plan["paths"]:
        print("REMOVE " + p)
    for s in plan["settings"]:
        print("REMOVE_SETTING " + s)
    for name in plan["mcp"]:
        print("REMOVE_MCP %s (%s)" % (name, MCP_JSON))
    for rung in plan["gate"]:
        print("REMOVE_GATE %s (%s)" % (rung, HARNESS_CONFIG))
    if plan["agents"]:
        print("REMOVE_AGENTS_MD строк модулей: %d" % plan["agents"])
    for k in plan["kept"]:
        print("REMOVE_KEPT %s: %s, остаётся" % (k["path"], k["why"]))
    for m in plan["machine"]:
        print("MACHINE_KEPT %s: на машине не удаляется; %s" % (m["title"], m["hint"]))


class Journal:
    """Steps of one copy, for rollback: created files and folders, and the saved original of every file it changed
    or removed (under .agents/.install-backup until finish)."""

    def __init__(self, proj):
        self.proj, self.created, self.dirs, self.saved, self.removed_dirs = proj, [], [], [], []
        shutil.rmtree(proj / BACKUP, ignore_errors=True)

    def save(self, rel, move=False):
        src, dst = self.proj / rel, self.proj / BACKUP / rel
        if rel in self.saved or not (src.exists() or src.is_symlink()):
            if move and (src.is_symlink() or src.is_file()):
                src.unlink()
            return
        dst.parent.mkdir(parents=True, exist_ok=True)
        if move:
            os.replace(src, dst)
        elif src.is_symlink():
            os.symlink(os.readlink(src), dst)
        else:
            shutil.copy2(src, dst)
        self.saved.append(rel)

    def write(self):
        data = {"files": self.created, "dirs": self.dirs, "saved": self.saved, "removed_dirs": self.removed_dirs}
        (self.proj / JOURNAL).write_text(json.dumps(data, indent=0) + "\n", encoding="utf-8")


def remove_modules(proj, plan, catalog, old_mods, mods, files, journal):
    """Take out what the plan lists. Files go to the backup (rollback puts them back); folders left empty go too,
    except those a remaining file lives in."""
    for rel in plan["delete"]:
        journal.save(rel, move=True)
    keep_dirs = {".agents/agents", ".agents/skills", ".agents/commands"}
    for rel in files:
        keep_dirs.update(p.as_posix() for p in Path(rel).parents)
    for rel in plan["delete"]:
        d = (proj / rel).parent
        while d != proj and d.relative_to(proj).as_posix() not in keep_dirs and d.is_dir() and not d.is_symlink() \
                and not any(d.iterdir()):
            d.rmdir()
            journal.removed_dirs.append(d.relative_to(proj).as_posix())
            d = d.parent
    if plan["mcp"]:
        cfg = _read_json(proj / MCP_JSON)
        for name in plan["mcp"]:
            cfg["mcpServers"].pop(name, None)
        (proj / MCP_JSON).write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if plan["gate"]:
        cfg, tpl = _read_json(proj / HARNESS_CONFIG), _read_json(TEMPLATE / HARNESS_CONFIG) or {}
        for rung in plan["gate"]:
            cfg[rung] = tpl.get(rung, "")
        (proj / HARNESS_CONFIG).write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    n = 0
    if (proj / AGENTS_MD).is_file():
        mine = (proj / AGENTS_MD).read_text(encoding="utf-8").splitlines(keepends=True)
        for line in _agents_gone(catalog, old_mods, mods):
            if line in mine:
                mine.remove(line)
                n += 1
        if n:
            (proj / AGENTS_MD).write_text("".join(mine), encoding="utf-8")
    print("REMOVE_OK модули: %s; файлов: %d, оставлено правленых: %d, MCP: %d, ступеней ворот: %d, строк AGENTS.md: %d"
          % (", ".join(plan["modules"]), len(plan["delete"]), len(plan["kept"]), len(plan["mcp"]), len(plan["gate"]), n))


def prune_queue(proj, answers, catalog, old_mods, mods):
    """Drop the queue items only removed modules had (done or not); the rest of the file stays."""
    path = proj / QUEUE
    if not path.is_file():
        return
    gone = set(queue_items(answers, catalog, False, old_mods)[1]) - set(queue_items(answers, catalog, False, mods)[1])
    gone |= {catalog["modules"][m]["queue"] for m in set(old_mods) - set(mods) if catalog["modules"][m].get("queue")}
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    kept = [l for l in lines if not (l[:6] in ("- [ ] ", "- [x] ") and l[6:].rstrip("\n") in gone)]
    if len(kept) != len(lines):
        path.write_text("".join(kept), encoding="utf-8")
        print("REMOVE_QUEUE: из %s убрано пунктов снятых модулей: %d" % (QUEUE, len(lines) - len(kept)))


def copy(proj, mods, answers, catalog, prune=False, dry_run=False):
    proj = Path(proj)
    old = _read_json(proj / PROFILE) if (proj / PROFILE).is_file() else None
    old_mods, retired, full = installed_choice(old, catalog)  # a retired module goes like a dropped one
    mods = set(mods)
    if not prune:
        kept = sorted(old_mods - mods)
        if kept:
            print("KEEP_INSTALLED: модули уже стоят и остаются (снять их: профиль без них, --profile или /start): " + ", ".join(kept))
        mods |= old_mods
    manifest = dict(old.get("files", {})) if old else {}
    plan = removal_plan(proj, old_mods | retired, mods, full, manifest)
    print_plan(plan)
    if dry_run:
        print("DRY_RUN: ничего не записано" + ("" if plan["modules"] else "; удалять нечего"))
        return
    proj.mkdir(parents=True, exist_ok=True)
    # external skills first: a failed fetch or a changed upstream stops the install before anything is written
    externals = [(e, fetch_external(e)) for m in sorted(mods) for e in catalog["modules"][m].get("external", [])]
    files = [r for r in template_files() if wanted(r, mods, catalog)]
    journal = Journal(proj)
    created, dirs, generated = journal.created, journal.dirs, dict(old.get("generated", {})) if old else {}
    existed = {rel for rel in MUTABLE if (proj / rel).exists() or (proj / rel).is_symlink()}
    if old:
        for rel in sorted(existed):
            journal.save(rel)
    kept = [k for k in (old.get("kept", []) if old else []) if k["module"] not in mods and k["path"].split(":")[0]
            and ((proj / k["path"].split(":")[0]).exists())]
    if plan["modules"]:
        remove_modules(proj, plan, full, old_mods | retired, mods, files, journal)
        for rel in plan["delete"]:
            manifest.pop(rel, None)
        kept = [k for k in kept if k["path"] not in {p["path"] for p in plan["kept"]}] + plan["kept"]
    index_files = files + kept_skill_marks(kept)

    def mkdir(folder):
        missing = [f for f in [folder, *folder.parents] if not f.exists()]
        dirs.extend(f.relative_to(proj).as_posix() for f in missing)
        folder.mkdir(parents=True, exist_ok=True)

    for rel in files:
        src, dst = TEMPLATE / rel, proj / rel
        if dst.exists() or dst.is_symlink():
            continue
        mkdir(dst.parent)
        if src.is_symlink():
            os.symlink(os.readlink(src), dst)
        elif rel in (SETTINGS, AGENTS_MD, INDEX):
            data = render(rel, src.read_bytes(), catalog, mods, index_files)
            dst.write_bytes(data)
            shutil.copymode(src, dst)
            if rel in GENERATED:
                generated[rel] = blob_sha(data)
        else:
            shutil.copy2(src, dst)
            manifest[rel] = blob_sha(dst.read_bytes())
        created.append(rel)
    for ext, src in externals:
        rel = ".agents/skills/" + ext["name"]
        if (proj / rel).exists():
            continue
        mkdir(proj / ".agents/skills")
        shutil.copytree(src, proj / rel, symlinks=True)
        dirs.append(rel)
        dirs.extend(rel + "/" + p.relative_to(src).as_posix() for p in sorted(src.rglob("*")) if p.is_dir())
        for p in sorted(src.rglob("*")):
            if p.is_file():
                created.append(rel + "/" + p.relative_to(src).as_posix())
                manifest[created[-1]] = blob_sha(p.read_bytes())
        print("EXTERNAL_OK %s (%s@%s)" % (ext["name"], ext["repo"].split("github.com/")[-1], ext["commit"][:12]))
    servers = {}
    for m in sorted(mods):
        servers.update(catalog["modules"][m].get("mcp", {}))
    if servers:
        merge_mcp(proj, servers)
    if "pi" in mods and not (proj / PI_MCP).exists() and not (proj / PI_MCP).is_symlink():
        if not (proj / MCP_JSON).exists():  # Pi reads MCP servers from .pi/mcp.json, a link to the shared file
            (proj / MCP_JSON).write_text('{\n  "mcpServers": {}\n}\n', encoding="utf-8")
        mkdir(proj / ".pi")
        os.symlink("../.mcp.json", proj / PI_MCP)
        created.append(PI_MCP)
    if "opencode" in mods and not (proj / OPENCODE).exists():
        opencode_config(proj)
    mkdir(proj / ".agents/agents")  # .claude/agents links here even when no agent is chosen
    if old:  # a second run: files generated from the old profile follow the new one
        gone_skills = {m.group(1) for rel in plan["delete"] for m in [SKILL_DIR.match(rel)] if m}
        for rel in GENERATED:
            path = proj / rel
            if rel in created or not path.is_file():
                continue
            data = render(rel, (TEMPLATE / rel).read_bytes(), catalog, mods, index_files)
            if path.read_bytes() == data:
                continue
            if blob_sha(path.read_bytes()) == generated.get(rel):
                path.write_bytes(data)
                generated[rel] = blob_sha(data)
                print("REGEN_OK " + rel)
                continue
            if plan["modules"]:  # edited by hand: only what the removed modules put there comes out
                text = path.read_text(encoding="utf-8")
                pruned = render_settings(text, catalog, mods) if rel == SETTINGS else "".join(
                    line for line in text.splitlines(keepends=True)
                    if not any(line.startswith("| `%s` |" % d.split("/")[2]) for d in gone_skills))
                if pruned != text:
                    path.write_text(pruned, encoding="utf-8")
                    print("REMOVE_PRUNED %s правлен вручную: из него убраны только записи снятых модулей" % rel)
                if path.read_bytes() == data:
                    continue
            Path(str(path) + ".wizard-new").write_bytes(data)
            print("REGEN_SKIPPED %s правлен вручную; версия под новый профиль рядом: %s.wizard-new" % (rel, rel))
        if AGENTS_MD not in created:
            n = merge_agents_md(proj, catalog, old_mods, mods)
            if n:
                print("AGENTS_MERGED: в AGENTS.md добавлено строк новых модулей: %d" % n)
    merged = dict(old.get("answers", {})) if old else {}
    old_planning = merged.get("planning")
    merged.update(answers)
    apply_planning(proj, catalog, merged.get("planning") or "builtin", old_planning, agents_md=AGENTS_MD in created or bool(old))
    apply_gate(proj, catalog, mods)
    vision_written = fill_vision(proj, answers, catalog)
    write_queue(proj, merged, catalog, vision_written, mods)
    if plan["modules"]:
        prune_queue(proj, merged, full, old_mods | retired, mods)
    prof = {"schema": 1, "catalog_version": catalog.get("version", 1), "modules": sorted(mods),
            "answers": merged, "generated": generated, "files": dict(sorted(manifest.items()))}
    if kept:
        prof["kept"] = kept
    (proj / PROFILE).write_text(json.dumps(prof, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for rel in MUTABLE:  # written by this run for the first time: rollback removes them
        if rel not in existed and rel not in created and ((proj / rel).exists() or (proj / rel).is_symlink()):
            created.append(rel)
    journal.write()
    print("COPY_OK %d файлов, модули: %s" % (len(created), ", ".join(sorted(mods)) or "только ядро"))


def rollback(proj):
    proj = Path(proj)
    j = proj / JOURNAL
    if not j.is_file():
        print("ROLLBACK_NOTHING: нет журнала последней установки")
        return
    journal = json.loads(j.read_text(encoding="utf-8"))
    created = journal["files"]
    j.unlink()
    for rel in created:
        p = proj / rel
        if p.is_symlink() or p.is_file():
            p.unlink()
    for rel in sorted(set(journal["dirs"]), key=lambda r: r.count("/"), reverse=True):
        d = proj / rel
        if d.is_dir() and not d.is_symlink() and not any(d.iterdir()):
            d.rmdir()
    for rel in journal.get("removed_dirs", []):
        (proj / rel).mkdir(parents=True, exist_ok=True)
    for rel in journal.get("saved", []):
        src, dst = proj / BACKUP / rel, proj / rel
        if not (src.exists() or src.is_symlink()):
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.is_symlink() or dst.is_file():
            dst.unlink()
        os.replace(src, dst)
    shutil.rmtree(proj / BACKUP, ignore_errors=True)
    restored = len(journal.get("saved", []))
    print("ROLLBACK_OK: убрано %d путей последней установки" % len(created) + (", возвращено %d" % restored if restored else ""))


def finish(proj):
    j = Path(proj) / JOURNAL
    if j.is_file():
        j.unlink()
    shutil.rmtree(Path(proj) / BACKUP, ignore_errors=True)


def agents_refs(text):
    """Commands and skills AGENTS.md names, outside the section of overrides for vendored skills
    (those lines are conditional by design: they apply only when the skill is there)."""
    out, skipping = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            skipping = line.startswith(VENDORED_SECTION)
        if not skipping:
            out.append(line)
    body = "\n".join(out)
    return set(re.findall(r"`/([a-z][\w-]*)[` ]", body)) | set(re.findall(r"skill `([\w-]+)`", body))


def doctor(proj, catalog):
    proj, fails = Path(proj), []
    settings = proj / SETTINGS
    if settings.is_file():
        try:
            data = json.loads(settings.read_text(encoding="utf-8"))
        except ValueError as e:
            data = {}
            fails.append("%s: не JSON (%s)" % (SETTINGS, e))
        for event, groups in data.get("hooks", {}).items():
            for g in groups:
                for h in g.get("hooks", []):
                    for rel in re.findall(r"\$\{?CLAUDE_PROJECT_DIR\}?/([^\s\"']+)", h.get("command", "")):
                        if not (proj / rel).exists():
                            fails.append("хук %s ссылается на отсутствующий файл %s" % (event, rel))
    for folder in (".agents/commands", ".claude", ".bb", ".pi", ".opencode"):
        d = proj / folder
        if d.is_dir():
            for p in sorted(d.iterdir()):
                if p.is_symlink() and not p.exists():
                    fails.append("битая ссылка %s -> %s" % (p.relative_to(proj).as_posix(), os.readlink(p)))
    have = {p.name for p in (proj / ".agents/skills").iterdir() if p.is_dir()} if (proj / ".agents/skills").is_dir() else set()
    known = installed_skills(template_files())
    agents = proj / AGENTS_MD
    if agents.is_file():
        for name in sorted(agents_refs(agents.read_text(encoding="utf-8"))):
            if name in known and name not in have:
                fails.append("AGENTS.md называет %s, а навыка нет" % name)
    index = proj / INDEX
    if index.is_file():
        rows = set(re.findall(r"^\| `([\w-]+)` \|", index.read_text(encoding="utf-8"), re.M))
        for name in sorted(rows - have):
            fails.append("INDEX.md: строка %s без папки навыка" % name)
        for name in sorted((have & known) - rows):
            fails.append("INDEX.md: навык %s без строки" % name)
    for k in (_read_json(proj / PROFILE) or {}).get("kept", []):
        if (proj / k["path"].split(":")[0]).exists():
            print("DOCTOR_NOTE %s: модуль %s снят, а это правлено вручную и оставлено; не нужно — удалить руками" % (k["path"], k["module"]))
    for line in fails:
        print("DOCTOR_FAIL " + line)
    print("DOCTOR_FAILED %d" % len(fails) if fails else "DOCTOR_OK")
    return not fails


def plain_externals(proj, catalog):
    """A plain install (no profile) copies template/ as it is. Third-party skills that used to live there now come
    from their authors' repositories (external entries with "plain": true): fetch, verify and copy them too.
    A skill that cannot be fetched is reported and skipped, the rest of the install stands."""
    if os.environ.get("NEW_PROJECT_NO_EXTERNALS") == "1":
        print("EXTERNALS_SKIPPED: NEW_PROJECT_NO_EXTERNALS=1")
        return
    proj = Path(proj)
    for mid in sorted(catalog["modules"]):
        for ext in catalog["modules"][mid].get("external", []):
            dst = proj / ".agents/skills" / ext["name"]
            if not ext.get("plain") or dst.exists() or dst.is_symlink():
                continue
            try:
                src = fetch_external(ext)
            except SystemExit as e:
                print("EXTERNAL_SKIPPED %s: %s" % (ext["name"], e))
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dst, symlinks=True)
            print("EXTERNAL_OK %s (%s@%s)" % (ext["name"], ext["repo"].split("github.com/")[-1], ext["commit"][:12]))


def main(argv):
    if len(argv) < 2 and not (argv and argv[0] == "modules"):
        sys.exit(__doc__)
    cmd, catalog = argv[0], load_catalog()
    if cmd == "copy":
        mods, answers, prune = resolve(argv[2:], catalog, prune=True)
        copy(argv[1], mods, answers, catalog, prune=prune, dry_run="--dry-run" in argv)
    elif cmd == "doctor":
        sys.exit(0 if doctor(argv[1], catalog) else 1)
    elif cmd == "rollback":
        rollback(argv[1])
    elif cmd == "finish":
        finish(argv[1])
    elif cmd == "opencode-config":
        if "opencode" in project_modules(argv[1], catalog):
            opencode_config(argv[1])
    elif cmd == "has":
        sys.exit(0 if argv[2] in project_modules(argv[1], catalog) else 1)
    elif cmd == "plain-externals":
        plain_externals(argv[1], catalog)
    elif cmd == "modules":
        print(" ".join(sorted(resolve(argv[1:], catalog)[0])))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
