"""Tests for install by profile: wizard/catalog.json, wizard/apply.py, install.sh --profile/--no-wizard/--doctor,
and upgrade.py on a project installed by profile.
Run: python3 -m unittest tests/test_wizard.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "template"
APPLY = ROOT / "wizard" / "apply.py"
sys.path.insert(0, str(ROOT / "wizard"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import apply as wizard  # noqa: E402
from test_install import Sandbox  # noqa: E402

CATALOG = wizard.load_catalog()
# Tests that compare installs with template/ use the catalog without external skills and MCP servers (those are
# fetched from GitHub); the loader has its own tests on a local fixture repository (class ExternalSkills).
_REAL = json.loads((ROOT / "wizard" / "catalog.json").read_text(encoding="utf-8"))
_LOCAL = json.loads(json.dumps(_REAL))
for _m in _LOCAL["modules"].values():
    _m.pop("external", None)
    _m.pop("mcp", None)
LOCAL_CATALOG = Path(tempfile.mkdtemp()) / "catalog.json"
LOCAL_CATALOG.write_text(json.dumps(_LOCAL, ensure_ascii=False))


def tracked():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "template"], capture_output=True, text=True).stdout
    return [line[len("template/"):] for line in out.splitlines() if line]


def run_apply(*args, catalog=None, cache=None, **extra):
    env = dict(os.environ, NEW_PROJECT_CATALOG=str(catalog or LOCAL_CATALOG), NEW_PROJECT_CACHE=str(cache or tempfile.mkdtemp()), **extra)
    p = subprocess.run([sys.executable, str(APPLY), *map(str, args)], capture_output=True, text=True, env=env)
    return p.returncode, p.stdout + p.stderr


def tmp():
    return Path(tempfile.mkdtemp()).resolve()


def snapshot(folder):
    """{relative path: bytes or link target} of everything under folder"""
    out = {}
    for root, dirs, files in os.walk(folder):
        here = Path(root)
        for name in list(dirs):
            if (here / name).is_symlink():
                dirs.remove(name)
                out[(here / name).relative_to(folder).as_posix()] = "-> " + os.readlink(here / name)
        for name in files:
            p = here / name
            out[p.relative_to(folder).as_posix()] = ("-> " + os.readlink(p)) if p.is_symlink() else p.read_bytes()
    return out


class Catalog(unittest.TestCase):
    def test_every_template_file_has_exactly_one_owner(self):
        # A file added to template/ without a line in the catalog turns this red: the base cannot grow past it.
        for rel in tracked():
            owners = [p for p in CATALOG["core"]["paths"] if wizard.matches(rel, p)]
            owners += [m for m, mod in CATALOG["modules"].items() if any(wizard.matches(rel, p) for p in mod["paths"])]
            self.assertEqual(len(owners), 1, f"{rel}: {owners or 'нет владельца в wizard/catalog.json'}")

    def test_every_path_of_the_catalog_names_something(self):
        files = tracked()
        patterns = [("core", p) for p in CATALOG["core"]["paths"]]
        patterns += [(m, p) for m, mod in CATALOG["modules"].items() for p in mod["paths"]]
        for who, p in patterns:
            self.assertTrue(any(wizard.matches(r, p) for r in files), f"{who}: {p}")

    def test_rules_point_at_real_text_and_real_modules(self):
        settings = (TPL / ".claude/settings.json").read_text()
        lines = (TPL / "AGENTS.md").read_text().splitlines()
        for rule in CATALOG["settings"]:
            self.assertIn(rule["match"], settings, rule)
            self.assertTrue(set(rule["modules"]) <= set(CATALOG["modules"]), rule)
        for rule in CATALOG["agents_md"]:
            self.assertEqual(sum(rule["anchor"] in line for line in lines), 1, rule["anchor"])
            self.assertTrue(set(rule["modules"]) <= set(CATALOG["modules"]), rule)
        for mid, mod in CATALOG["modules"].items():
            self.assertTrue(set(mod.get("requires", [])) <= set(CATALOG["modules"]), mid)
            self.assertTrue(mod.get("title") and mod.get("desc") and mod.get("step"), mid)

    def test_traces_stay_out_of_git(self):
        self.assertIn("traces/", (TPL / ".gitignore").read_text().splitlines())


class Copy(unittest.TestCase):
    def test_full_profile_is_the_whole_template(self):
        d = tmp()
        code, out = run_apply("copy", d / "all", "--all")
        self.assertEqual(code, 0, out)
        (d / "tar").mkdir()
        subprocess.run(f"cd '{TPL}' && tar --exclude='*.key' --exclude='.DS_Store' --exclude='__pycache__' -cf - . "
                       f"| (cd '{d / 'tar'}' && tar -xkf -)", shell=True, check=True)
        got = snapshot(d / "all")
        for rel in (wizard.PROFILE, wizard.JOURNAL, wizard.QUEUE, ".mcp.json", ".pi/mcp.json", "opencode.jsonc"):  # written by apply, not copied
            got.pop(rel)
        # the gate rungs of the chosen modules are switched on in the harness config, the rest of it is the template's
        cfg = json.loads(got.pop(wizard.HARNESS_CONFIG))
        want = json.loads((TPL / wizard.HARNESS_CONFIG).read_text())
        for mod in CATALOG["modules"].values():
            want.update(mod.get("gate", {}))
        self.assertEqual(cfg, want)
        tar = snapshot(d / "tar")
        tar.pop(wizard.HARNESS_CONFIG)
        self.assertEqual(got, tar)

    def test_core_only_has_no_module_and_passes_doctor(self):
        d = tmp() / "p"
        code, out = run_apply("copy", d, "--core")
        self.assertEqual(code, 0, out)
        for gone in (".agents/skills/manager", ".agents/skills/unlazy", ".agents/hooks/trace.py", ".agents/commands/crew.md"):
            self.assertFalse((d / gone).exists(), gone)
        settings = (d / ".claude/settings.json").read_text()
        for word in ("trace.py", "unlazy", "pre_tool_use_judge", "graft", "rtk"):
            self.assertNotIn(word, settings)
        self.assertIn("pre_tool_use_secrets.py", settings)
        self.assertNotIn("/manager", (d / "AGENTS.md").read_text())
        self.assertNotIn("postgres.md", (d / "AGENTS.md").read_text())  # import line and its hint both go
        self.assertEqual(json.loads((d / wizard.PROFILE).read_text())["modules"], [])
        self.assertEqual(run_apply("doctor", d)[0], 0)

    def test_every_module_alone_with_the_core_passes_doctor(self):
        base = tmp()
        for mid in CATALOG["modules"]:
            with self.subTest(module=mid):
                prof = base / f"{mid}.json"
                prof.write_text(json.dumps({"modules": [mid]}))
                d = base / mid
                code, out = run_apply("copy", d, "--profile", prof)
                self.assertEqual(code, 0, out)
                code, out = run_apply("doctor", d)
                self.assertEqual(code, 0, out)
                for rel in CATALOG["modules"][mid]["paths"]:
                    self.assertTrue((d / rel.rstrip("/")).exists() or (d / rel.rstrip("/")).is_symlink(), rel)

    def test_unknown_module_is_refused(self):
        prof = tmp() / "p.json"
        prof.write_text(json.dumps({"modules": ["nope"]}))
        code, out = run_apply("copy", prof.parent / "x", "--profile", prof)
        self.assertNotEqual(code, 0)
        self.assertIn("nope", out)
        self.assertFalse((prof.parent / "x").exists())

    def test_copy_never_overwrites(self):
        d = tmp() / "p"
        d.mkdir()
        (d / "AGENTS.md").write_text("мои правила\n")
        run_apply("copy", d, "--core")
        self.assertEqual((d / "AGENTS.md").read_text(), "мои правила\n")


class Doctor(unittest.TestCase):
    def installed(self):
        d = tmp() / "p"
        run_apply("copy", d, "--all")
        return d

    def test_hook_on_a_missing_script_is_caught(self):
        d = self.installed()
        (d / ".agents/hooks/trace.py").unlink()
        code, out = run_apply("doctor", d)
        self.assertEqual(code, 1)
        self.assertIn("DOCTOR_FAIL хук", out)
        self.assertIn(".agents/hooks/trace.py", out)

    def test_broken_command_link_and_missing_skill_are_caught(self):
        d = self.installed()
        shutil.rmtree(d / ".agents/skills/manager")
        code, out = run_apply("doctor", d)
        self.assertEqual(code, 1)
        self.assertIn("AGENTS.md называет manager", out)
        self.assertIn("INDEX.md: строка manager", out)
        shutil.rmtree(d / ".agents/skills/deploy")
        self.assertIn("битая ссылка .agents/commands/deploy.md", run_apply("doctor", d)[1])

    def test_rollback_removes_only_what_the_copy_created(self):
        d = tmp() / "p"
        d.mkdir()
        (d / "mine.txt").write_text("x")
        run_apply("copy", d, "--core")
        code, out = run_apply("rollback", d)
        self.assertEqual(code, 0, out)
        self.assertEqual(sorted(p.name for p in d.iterdir()), ["mine.txt"])


class InstallScript(unittest.TestCase):
    def test_no_wizard_installs_the_core_and_skips_module_steps(self):
        s = Sandbox(); d = s.target()
        code, out = s.run("--no-wizard", cwd=d)
        self.assertEqual(code, 0, out)
        self.assertIn("DOCTOR_OK", out)
        for marker in ("GRAFT_SKIPPED", "CONTEXT7_SKIPPED", "YTKB_SKIPPED", "LAVISH_SKIPPED"):
            self.assertIn(marker, out)
        self.assertFalse((d / ".mcp.json").exists())
        self.assertFalse((d / ".agents/skills/manager").exists())
        self.assertTrue((d / ".agents/skills/kickoff/SKILL.md").is_file())
        self.assertFalse((d / wizard.JOURNAL).exists())
        self.assertEqual(json.loads((d / wizard.PROFILE).read_text())["modules"], [])

    def test_profile_installs_the_chosen_modules(self):
        s = Sandbox(); d = s.target()
        prof = s.tmp / "profile.json"
        prof.write_text(json.dumps({"modules": ["manager", "context7"]}))
        code, out = s.run("--profile", str(prof), cwd=d)
        self.assertEqual(code, 0, out)
        self.assertTrue((d / ".agents/skills/manager/SKILL.md").is_file())
        self.assertFalse((d / ".agents/skills/unlazy").exists())
        self.assertIn("context7", json.loads((d / ".mcp.json").read_text())["mcpServers"])
        self.assertIn("YTKB_SKIPPED", out)
        code, out = s.run("--doctor", cwd=d)
        self.assertEqual(code, 0, out)

    def test_plain_install_still_installs_everything(self):
        s = Sandbox(); d = s.target()
        code, out = s.run(cwd=d)
        self.assertEqual(code, 0, out)
        self.assertIn("DOCTOR_OK", out)
        self.assertFalse((d / wizard.PROFILE).exists())
        self.assertTrue((d / ".agents/skills/manager/SKILL.md").is_file())


class UpgradeByProfile(unittest.TestCase):
    def test_upgrade_keeps_unchosen_modules_out_and_regenerates_settings(self):
        base = tmp() / "base"
        shutil.copytree(ROOT, base, symlinks=True, ignore=shutil.ignore_patterns(".git", ".env", "__pycache__", ".bb", "integrations"))
        git = lambda *a: subprocess.run(["git", "-C", str(base), *a], check=True, capture_output=True)
        git("init", "-q"); git("add", "-A"); git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
        proj = tmp() / "proj"
        subprocess.run([sys.executable, str(base / "wizard/apply.py"), "copy", str(proj), "--core"], check=True, capture_output=True)
        # The base moves on: a module file changes and the settings get a new core permission.
        (base / "template/.agents/skills/manager/SKILL.md").write_text("manager v2\n")
        settings = json.loads((base / "template/.claude/settings.json").read_text())
        settings["permissions"]["allow"].append("Bash(echo new-core-rule)")
        (base / "template/.claude/settings.json").write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
        git("add", "-A"); git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "v2")
        p = subprocess.run([sys.executable, str(base / "upgrade.py"), str(base), str(proj), "--apply"], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("manager", p.stdout)
        self.assertFalse((proj / ".agents/skills/manager").exists())
        self.assertIn("UPGRADE_UPDATED .claude/settings.json", p.stdout)
        new = (proj / ".claude/settings.json").read_text()
        self.assertIn("new-core-rule", new)
        self.assertNotIn("trace.py", new)
        self.assertEqual(subprocess.run([sys.executable, str(base / "wizard/apply.py"), "doctor", str(proj)]).returncode, 0)


if __name__ == "__main__":
    unittest.main()


class Steps(unittest.TestCase):
    def test_every_module_is_offered_in_exactly_one_step(self):
        listed = [m for s in CATALOG["steps"] for m in s.get("modules", []) + [x for g in s.get("groups", []) for x in g["modules"]]]
        self.assertEqual(sorted(listed), sorted(CATALOG["modules"]))
        for step in CATALOG["steps"]:
            for m in step.get("modules", []) + [x for g in step.get("groups", []) for x in g["modules"]]:
                self.assertEqual(CATALOG["modules"][m]["step"], step["id"], m)
            if step["kind"] == "answer":
                self.assertTrue(any(o.get("default") and not o.get("later") for o in step["options"]), step["id"])
                for o in step["options"]:
                    self.assertTrue(set(o.get("modules", [])) <= set(CATALOG["modules"]), o)

    def test_vision_questions_name_real_sections(self):
        vision = (TPL / "VISION.md").read_text()
        step = next(s for s in CATALOG["steps"] if s["kind"] == "vision")
        for q in step["questions"]:
            self.assertRegex(vision, re.escape(q["section"]) + r"\n\s*(\n## |\Z)", q["id"])


class SecondRun(unittest.TestCase):
    def test_adding_a_module_regenerates_settings_and_merges_agents_md(self):
        d = tmp() / "p"
        run_apply("copy", d, "--core")
        run_apply("finish", d)
        prof = d.parent / "add.json"
        prof.write_text(json.dumps({"modules": ["manager", "trace"]}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        self.assertIn("REGEN_OK .claude/settings.json", out)
        self.assertIn("AGENTS_MERGED", out)
        self.assertIn("trace.py", (d / ".claude/settings.json").read_text())
        self.assertIn("`/manager <цель>`", (d / "AGENTS.md").read_text())
        self.assertIn("| `manager` |", (d / ".agents/skills/INDEX.md").read_text())
        self.assertEqual(run_apply("doctor", d)[0], 0)

    def test_adding_to_an_edited_settings_leaves_the_new_version_beside_it(self):
        d = tmp() / "p"
        prof = d.parent / "m.json"
        prof.write_text(json.dumps({"modules": ["manager"]}))
        run_apply("copy", d, "--profile", prof)
        (d / ".claude/settings.json").write_text((d / ".claude/settings.json").read_text().replace('"deny": [', '"deny": [\n      "Read(mine)",'))
        prof.write_text(json.dumps({"modules": ["manager", "trace"]}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertIn("REGEN_SKIPPED", out)
        self.assertTrue((d / ".claude/settings.json.wizard-new").is_file())
        self.assertIn("Read(mine)", (d / ".claude/settings.json").read_text())
        self.assertEqual(json.loads((d / wizard.PROFILE).read_text())["modules"], ["manager", "trace"])

    def test_vision_answers_and_queue(self):
        d = tmp() / "p"
        prof = d.parent / "v.json"
        prof.write_text(json.dumps({"modules": [], "answers": {"ui": "yes", "stack": "help", "harness": "claude",
                                                               "vision": {"idea": "Трекер привычек", "never": "Рекламы", "known": "Next.js"}}}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        vision = (d / "VISION.md").read_text()
        self.assertIn("## Идея (как есть)\nТрекер привычек\n", vision)
        self.assertIn("## Чего точно не должно быть\nРекламы\n", vision)
        self.assertIn("## Для кого и какая у них боль\n\n", vision)  # unanswered section stays empty
        self.assertTrue(vision.rstrip().endswith("ссылки)\nNext.js"), vision[-120:])
        queue = (d / wizard.QUEUE).read_text()
        self.assertIn("Стек не выбран", queue)
        self.assertIn("VISION.md", queue)
        self.assertIn("- Harness: Claude Code", queue)


class Server(unittest.TestCase):
    def start(self, s, proj):
        p = subprocess.Popen([sys.executable, "-u", str(s.base / "wizard/serve.py"), str(proj), "--no-open"],
                             stdout=subprocess.PIPE, text=True, env=s.env())
        self.addCleanup(p.kill)
        url = None
        while not url:
            line = p.stdout.readline()
            self.assertTrue(line, "serve.py вышел без WIZARD_URL")
            if line.startswith("WIZARD_URL "):
                url = line.split()[1]
        return p, url

    def request(self, url, path, body=None, token=True):
        import urllib.request, urllib.error
        base, tok = url.split("/?t=")
        req = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-Wizard-Token": tok if token else "", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_token_choice_install_and_log(self):
        s = Sandbox(key="test-not-a-real-key-0123456789"); d = s.target()
        p, url = self.start(s, d)
        self.assertEqual(self.request(url, "/api/state", token=False)[0], 403)
        code, state = self.request(url, "/api/state")
        self.assertEqual(code, 200)
        self.assertEqual([st["id"] for st in state["steps"]], [st["id"] for st in CATALOG["steps"]])
        self.assertTrue(state["keys"]["OPENROUTER_API_KEY"])
        self.assertNotIn("test-not-a-real-key", json.dumps(state))  # names of keys only, never values
        self.assertEqual(self.request(url, "/api/apply", {"modules": ["rm -rf /"]})[0], 400)
        code, _ = self.request(url, "/api/apply", {"modules": ["manager"], "answers": {"ui": "no", "harness": "claude"}})
        self.assertEqual(code, 202)
        self.assertEqual(self.request(url, "/api/apply", {"modules": []})[0], 400)  # one install per server
        for _ in range(240):
            code, log = self.request(url, "/api/log?from=0")
            if log["done"]:
                break
            import time; time.sleep(0.5)
        self.assertEqual(log["code"], 0, "\n".join(log["lines"]))
        self.assertIn("DOCTOR_OK", log["lines"])
        self.assertEqual(json.loads((d / wizard.PROFILE).read_text())["modules"], ["manager"])


class StartSkill(unittest.TestCase):
    def test_setup_installs_the_start_skill_globally(self):
        s = Sandbox()
        code, out = s.run("--setup", cwd=s.tmp)
        self.assertEqual(code, 0, out)
        skill = s.home / ".agents/skills/start/SKILL.md"
        text = skill.read_text()
        self.assertTrue(text.startswith("---\nname: start\n"))
        self.assertIn("new-project --wizard", text)
        self.assertTrue((s.home / ".claude/skills/start").is_symlink())


class PlanningContract(unittest.TestCase):
    def gate(self, contract=None):
        d = tmp() / "p"
        run_apply("copy", d, "--core")
        if contract is not None:
            base = json.loads((d / ".agents/planning.json").read_text())
            base.update(contract)
            (d / ".agents/planning.json").write_text(json.dumps(base))
        p = subprocess.run([sys.executable, "harness/ci.py", "--quick"], cwd=d, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_builtin_contract_names_real_files_and_commands(self):
        c = json.loads((TPL / ".agents/planning.json").read_text())
        self.assertEqual(c["framework"], "builtin")
        for key in ("spec", "roadmap", "plans", "progress", "backlog"):
            self.assertTrue((TPL / c[key]).is_file(), key)
        for key in ("next", "start", "review", "done", "validate"):
            self.assertIn(".agents/scripts/tasks.py", c[key], key)
        self.assertIn(".agents/planning.json", (TPL / "AGENTS.md").read_text())

    def test_gate_checks_the_backlog_named_by_the_contract(self):
        code, out = self.gate()
        self.assertEqual(code, 0, out)
        self.assertIn("TASKS_OK", out)
        code, out = self.gate({"validate": "echo CONTRACT_VALIDATE_RAN"})
        self.assertEqual(code, 0, out)
        self.assertIn("CONTRACT_VALIDATE_RAN", out)
        code, out = self.gate({"validate": "false"})
        self.assertNotEqual(code, 0, out)
        code, out = self.gate({"validate": ""})
        self.assertEqual(code, 0, out)
        self.assertIn("TASKS_SKIPPED the planning contract has no validate command", out)


class ExternalSkills(unittest.TestCase):
    """The loader: an external skill is fetched at its pinned commit, checked against the audited digest,
    cached and copied into the project; its MCP servers go to .mcp.json."""

    def fixture(self):
        d = Path(tempfile.mkdtemp()).resolve()
        repo = d / "repo"
        (repo / "skills/demo/scripts").mkdir(parents=True)
        (repo / "skills/demo/SKILL.md").write_text("---\nname: demo\ndescription: Demo skill. Use when testing.\n---\n")
        (repo / "skills/demo/scripts/run.py").write_text("print('hi')\n")
        git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True)
        git("init", "-q"); git("add", "-A"); git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "v1")
        commit = git("rev-parse", "HEAD").stdout.strip()
        cat = json.loads(LOCAL_CATALOG.read_text())
        cat["modules"]["demo"] = {"step": "skills", "title": "Demo", "desc": "demo", "paths": [],
                                  "external": [{"name": "demo", "repo": repo.as_uri(), "commit": commit, "path": "skills/demo",
                                                "digest": wizard.tree_digest(repo / "skills/demo"), "verdict": "APPROVE"}],
                                  "mcp": {"demo-mcp": {"command": "npx", "args": ["-y", "demo-mcp@1.0.0"]}}}
        path = d / "catalog.json"
        path.write_text(json.dumps(cat, ensure_ascii=False))
        prof = d / "p.json"
        prof.write_text(json.dumps({"modules": ["demo"]}))
        return d, repo, path, prof

    def test_fetch_verify_copy_mcp_and_rollback(self):
        d, repo, cat, prof = self.fixture()
        cache = d / "cache"
        code, out = run_apply("copy", d / "proj", "--profile", prof, catalog=cat, cache=cache)
        self.assertEqual(code, 0, out)
        self.assertIn("EXTERNAL_OK demo", out)
        self.assertEqual((d / "proj/.agents/skills/demo/scripts/run.py").read_text(), "print('hi')\n")
        self.assertEqual(json.loads((d / "proj/.mcp.json").read_text())["mcpServers"]["demo-mcp"]["args"][-1], "demo-mcp@1.0.0")
        self.assertTrue(any(cache.rglob("run.py")))
        self.assertEqual(run_apply("doctor", d / "proj", catalog=cat)[0], 0)
        run_apply("rollback", d / "proj")
        self.assertFalse((d / "proj/.agents/skills/demo").exists())
        self.assertFalse((d / "proj/.mcp.json").exists())

    def test_changed_upstream_is_refused_before_anything_is_written(self):
        d, repo, cat, prof = self.fixture()
        data = json.loads(cat.read_text())
        data["modules"]["demo"]["external"][0]["digest"] = "sha256:" + "0" * 64
        cat.write_text(json.dumps(data, ensure_ascii=False))
        code, out = run_apply("copy", d / "proj", "--profile", prof, catalog=cat)
        self.assertNotEqual(code, 0)
        self.assertIn("не совпадает с проверенным", out)
        self.assertFalse((d / "proj").exists() and any((d / "proj").iterdir()))

    def test_plain_install_fetches_only_skills_marked_plain(self):
        d, repo, cat, prof = self.fixture()
        data = json.loads(cat.read_text())
        plain = dict(data["modules"]["demo"]["external"][0], name="demo-plain", plain=True)
        data["modules"]["demo"]["external"].append(plain)
        cat.write_text(json.dumps(data, ensure_ascii=False))
        proj = d / "plain"; proj.mkdir()
        code, out = run_apply("plain-externals", proj, catalog=cat, cache=d / "cache", NEW_PROJECT_NO_EXTERNALS="0")
        self.assertEqual(code, 0, out)
        self.assertTrue((proj / ".agents/skills/demo-plain/scripts/run.py").is_file())
        self.assertFalse((proj / ".agents/skills/demo").exists())
        self.assertIn("EXTERNAL_OK demo-plain", out)

    def test_plain_install_skips_a_skill_it_cannot_fetch(self):
        d, repo, cat, prof = self.fixture()
        data = json.loads(cat.read_text())
        data["modules"]["demo"]["external"][0].update(plain=True, digest="sha256:" + "0" * 64)
        cat.write_text(json.dumps(data, ensure_ascii=False))
        proj = d / "plain"; proj.mkdir()
        code, out = run_apply("plain-externals", proj, catalog=cat, cache=d / "cache", NEW_PROJECT_NO_EXTERNALS="0")
        self.assertEqual(code, 0, out)
        self.assertIn("EXTERNAL_SKIPPED demo", out)
        self.assertFalse((proj / ".agents/skills/demo").exists())

    def test_moved_skills_are_plain_externals_and_not_in_the_template(self):
        moved = [e for m in _REAL["modules"].values() for e in m.get("external", []) if e.get("plain")]
        self.assertGreaterEqual(len(moved), 15)
        for e in moved:
            self.assertFalse((ROOT / "template/.agents/skills" / e["name"]).exists(), e["name"])

    def test_cache_serves_when_the_source_is_gone(self):
        d, repo, cat, prof = self.fixture()
        cache = d / "cache"
        run_apply("copy", d / "one", "--profile", prof, catalog=cat, cache=cache)
        shutil.rmtree(repo)
        code, out = run_apply("copy", d / "two", "--profile", prof, catalog=cat, cache=cache)
        self.assertEqual(code, 0, out)
        self.assertTrue((d / "two/.agents/skills/demo/SKILL.md").is_file())

    def test_real_catalog_externals_are_pinned_and_audited(self):
        for mid, mod in _REAL["modules"].items():
            for e in mod.get("external", []):
                with self.subTest(module=mid, skill=e["name"]):
                    self.assertRegex(e["commit"], r"^[0-9a-f]{40}$")
                    self.assertRegex(e["digest"], r"^sha256:[0-9a-f]{64}$")
                    self.assertIn(e["verdict"], ("APPROVE", "CAUTION"))
                    if e["verdict"] == "CAUTION":
                        self.assertTrue(e.get("approved"))
                    if e.get("baseline"):
                        self.assertTrue((ROOT / e["baseline"]).is_file(), e["baseline"])
            for name, server in mod.get("mcp", {}).items():
                self.assertRegex(" ".join(server.get("args", [])), r"@\d+\.\d+\.\d+", f"{mid}:{name} без закреплённой версии")

    @unittest.skipUnless(os.environ.get("NEW_PROJECT_NET_TESTS") == "1", "сетевой тест: NEW_PROJECT_NET_TESTS=1")
    def test_real_externals_match_their_digests(self):
        for mod in _REAL["modules"].values():
            for e in mod.get("external", []):
                with self.subTest(skill=e["name"]):
                    wizard.CACHE = Path(tempfile.mkdtemp())
                    self.assertEqual(wizard.tree_digest(wizard.fetch_external(e)), e["digest"])


class PiHarness(unittest.TestCase):
    def test_pi_module_installs_extension_links_and_trust_reminder(self):
        d = tmp() / "p"
        prof = d.parent / "pi.json"
        prof.write_text(json.dumps({"modules": ["pi"], "answers": {"harness": "pi"}}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        self.assertTrue((d / ".pi/extensions/claude-hooks.ts").is_file())
        self.assertTrue((d / ".pi/prompts/ship.md").is_file())  # link to .agents/commands resolves
        self.assertEqual(os.readlink(d / ".pi/mcp.json"), "../.mcp.json")
        self.assertTrue((d / ".pi/mcp.json").is_file())
        self.assertIn("/trust", (d / wizard.QUEUE).read_text())
        self.assertIn("- Harness: Pi", (d / wizard.QUEUE).read_text())
        self.assertEqual(run_apply("doctor", d)[0], 0)
        ext = (TPL / ".pi/extensions/claude-hooks.ts").read_text()
        for event in ("tool_call", "input", "before_agent_start", "agent_before_settle", "session_shutdown"):
            self.assertIn(f'pi.on("{event}"', ext)
        self.assertIn("claude_compat.py", ext)


class OpenCodeHarness(unittest.TestCase):
    def test_opencode_module_plugin_commands_init_stub_and_config(self):
        d = tmp() / "p"
        prof = d.parent / "oc.json"
        prof.write_text(json.dumps({"modules": ["opencode"], "answers": {"harness": "opencode"}}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        self.assertTrue((d / ".opencode/plugins/claude-hooks.ts").is_file())
        self.assertTrue((d / ".opencode/commands/ship.md").is_file())
        self.assertIn("AGENTS.md", (d / ".opencode/command/init.md").read_text())
        self.assertIn("OpenCode", (d / wizard.QUEUE).read_text())
        self.assertEqual(run_apply("doctor", d)[0], 0)
        plugin = (TPL / ".opencode/plugins/claude-hooks.ts").read_text()
        for needle in ('ctx.tool.hook("execute.before"', 'ctx.session.hook("experimental.idle"', "ctx.session.synthetic", "claude_compat.py"):
            self.assertIn(needle, plugin)

    def test_config_is_built_from_mcp_json_without_keys(self):
        d = tmp() / "p"
        d.mkdir(parents=True)
        (d / ".mcp.json").write_text(json.dumps({"mcpServers": {
            "yt-ai-kb": {"type": "http", "url": "https://x/mcp", "headersHelper": "python3 .agents/scripts/mcp_headers.py YT_AI_KB_API_KEY"},
            "context7": {"type": "http", "url": "https://c/mcp", "headersHelper": "python3 .agents/scripts/context7_headers.py"},
            "awwwards": {"command": "npx", "args": ["-y", "awwwards-mcp@1.22.0"]}}}))
        wizard.opencode_config(d)
        text = (d / "opencode.jsonc").read_text()
        cfg = json.loads("\n".join(l for l in text.splitlines() if not l.startswith("//")))
        servers = cfg["mcp"]["servers"]
        self.assertEqual(servers["yt-ai-kb"]["headers"]["Authorization"], "Bearer {env:YT_AI_KB_API_KEY}")
        self.assertEqual(servers["context7"]["headers"]["Authorization"], "Bearer {env:CONTEXT7_API_KEY}")
        self.assertEqual(servers["awwwards"], {"type": "local", "command": ["npx", "-y", "awwwards-mcp@1.22.0"]})
        self.assertEqual(cfg["instructions"], ["NOTES.md"])


class Orchestration(unittest.TestCase):
    def test_harness_bound_modules_name_real_harness_options(self):
        harness = next(s for s in CATALOG["steps"] if s["id"] == "harness")
        ids = {o["id"] for o in harness["options"]}
        for mid, mod in CATALOG["modules"].items():
            self.assertTrue(set(mod.get("harness", [])) <= ids, mid)

    def test_orchestrators_install_and_queue_their_consent_steps(self):
        d = tmp() / "p"
        prof = d.parent / "o.json"
        prof.write_text(json.dumps({"modules": ["firstmate", "openrig", "superagent"], "answers": {"harness": "claude"}}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        self.assertTrue((d / ".agents/commands/firstmate.md").is_file())
        queue = (d / wizard.QUEUE).read_text()
        for needle in ("/firstmate", "OpenRig", "~/.codex/config.toml", "Superagent", "danger-full-access"):
            self.assertIn(needle, queue)
        self.assertEqual(run_apply("doctor", d)[0], 0)


class TokenEconomizer(unittest.TestCase):
    """microsoft/TokenEconomizer: an experimental machine-wide plugin, off by default, installed on /kickoff after a yes."""
    MOD = CATALOG["modules"]["tokeneconomizer"]

    def queue(self, harness):
        d = tmp() / "p"
        prof = d.parent / "te.json"
        prof.write_text(json.dumps({"modules": ["tokeneconomizer"], "answers": {"harness": harness}}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        self.assertEqual(run_apply("doctor", d)[0], 0)
        return d, (d / wizard.QUEUE).read_text()

    def test_catalog_card(self):
        addons = next(s for s in CATALOG["steps"] if s["id"] == "addons")
        self.assertIn("tokeneconomizer", addons["modules"])
        m = self.MOD
        self.assertFalse(m["default"])
        self.assertTrue(m["experimental"] and m["tokens"])
        self.assertEqual(m["paths"], [])  # nothing lands in the project from the base
        self.assertEqual(m["harness"], ["claude", "pi"])  # the upstream-supported harnesses the wizard offers
        self.assertEqual(m["plugin"]["repo"], "https://github.com/microsoft/TokenEconomizer")
        for word in ("haiku", "подписк", "unlazy", "refine"):
            self.assertIn(word, m["desc"])
        self.assertIn("tokeneconomizer", m["uninstall"])
        self.assertIn('tag("эксп.", "exp")', (ROOT / "wizard/ui/app.js").read_text())
        self.assertIn('"experimental"', (ROOT / "wizard/serve.py").read_text())  # the server passes the flag to the UI

    def test_claude_queue_pins_the_commit_and_installs_the_plugin(self):
        d, queue = self.queue("claude")
        line = next(l for l in queue.splitlines() if "TokenEconomizer" in l)
        commit = self.MOD["plugin"]["commit"]
        for needle in ("«да»", "checkout --detach " + commit, "rev-parse HEAD", "~/.new-project/plugins/tokeneconomizer",
                       "claude plugin marketplace add", "claude plugin install tokeneconomizer@tokeneconomizer", "Codex", "envfacts"):
            self.assertIn(needle, line)
        self.assertNotIn("pi install", line)
        self.assertNotIn("curl", line)
        self.assertFalse((d / ".claude/settings.local.json").exists())

    def test_pi_queue_uses_pi_install_from_the_pinned_clone(self):
        _, queue = self.queue("pi")
        line = next(l for l in queue.splitlines() if "TokenEconomizer" in l)
        self.assertIn("pi install ~/.new-project/plugins/tokeneconomizer", line)
        self.assertIn(self.MOD["plugin"]["commit"], line)
        self.assertNotIn("claude plugin", line)

    def test_removal_keeps_the_plugin_on_the_machine_with_a_hint(self):
        d, _ = self.queue("claude")
        prof = d.parent / "none.json"
        prof.write_text(json.dumps({"modules": [], "answers": {"harness": "claude"}}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        self.assertIn("MACHINE_KEPT TokenEconomizer", out)
        self.assertIn("claude plugin uninstall tokeneconomizer@tokeneconomizer", out)
        self.assertNotIn("TokenEconomizer", (d / wizard.QUEUE).read_text())


class StackModules(unittest.TestCase):
    def test_stack_options_bring_modules_that_fit_them(self):
        stack = next(s for s in CATALOG["steps"] if s["id"] == "stack")
        for o in stack["options"]:
            for m in o.get("modules", []):
                when = CATALOG["modules"][m].get("when", {}).get("stack")
                self.assertTrue(when is None or o["id"] in when, f"{o['id']} -> {m}")

    def test_crewai_queues_its_setup(self):
        d = tmp() / "p"
        prof = d.parent / "c.json"
        prof.write_text(json.dumps({"modules": ["crewai"]}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        self.assertIn("crewai create", (d / wizard.QUEUE).read_text())


class UiGroups(unittest.TestCase):
    def test_radio_groups_default_to_at_most_one_choice(self):
        for step in CATALOG["steps"]:
            for g in step.get("groups", []):
                if g.get("kind") == "radio":
                    defaults = [m for m in g["modules"] if CATALOG["modules"][m].get("default")]
                    self.assertLessEqual(len(defaults), 1, (step["id"], g["label"], defaults))


class QaStep(unittest.TestCase):
    def test_qa_modules_follow_the_stack(self):
        mods = CATALOG["modules"]
        self.assertEqual(mods["oxlint"]["when"], {"ui": ["yes"], "stack": ["ts", "react", "rn"]})
        self.assertTrue(mods["oxlint"]["default"])
        self.assertNotIn("anti_slop", mods)
        for m in ("playwright", "bombadil"):
            self.assertEqual(set(mods[m]["when"]["stack"]), {"html", "ts", "react"}, m)
        step = next(s for s in CATALOG["steps"] if s["id"] == "qa")
        grouped = [m for g in step["groups"] for m in g["modules"]]
        self.assertEqual(sorted(grouped), sorted(m for m, v in mods.items() if v["step"] == "qa"))

    def test_qa_installs_are_queued_pinned_and_without_install_scripts(self):
        d = tmp() / "p"
        prof = d.parent / "q.json"
        prof.write_text(json.dumps({"modules": ["oxlint", "playwright", "bombadil", "agent_desktop", "codex_tests"]}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        queue = (d / wizard.QUEUE).read_text()
        for needle in ("@cloudflare/oxlint-config@0.2.0", "tsrs@7.1.0-beta.tsrs6", "oxlint.config.ts", "migrate-oxlint-config",
                       "@playwright/test@1.65.1", "@axe-core/playwright@4.14.1",
                       "@antithesishq/bombadil@0.8.0", "v1.3.1", "checksums.txt"):
            self.assertIn(needle, queue)
        for line in queue.splitlines():
            if "npm install" in line:
                self.assertIn("--ignore-scripts", line)
                self.assertNotIn("@latest", line)
        self.assertNotIn("curl", queue)
        for skill in ("e2e-playwright", "bombadil", "codex-tests"):
            self.assertTrue((d / ".agents/skills" / skill / "SKILL.md").is_file(), skill)


class RetiredModules(unittest.TestCase):
    """anti_slop left the catalog for oxlint: an old profile gets the successor, the old skill and queue item go."""

    def setup(self, edited=False):
        d = tmp()
        cat = json.loads(LOCAL_CATALOG.read_text())
        old = d / "old-skill"
        (old / "assets").mkdir(parents=True)
        (old / "SKILL.md").write_text("---\nname: install-anti-slop\ndescription: old.\n---\n")
        (old / "assets/rule.ts").write_text("export {}\n")
        cat["retired"]["anti_slop"]["external"][0]["digest"] = wizard.tree_digest(old)
        path = d / "catalog.json"
        path.write_text(json.dumps(cat, ensure_ascii=False))
        prof = d / "p.json"
        prof.write_text(json.dumps({"modules": ["anti_slop", "playwright"], "answers": {"ui": "yes", "stack": "ts"}}))
        proj = d / "proj"
        self.assertEqual(run_apply("copy", proj, "--profile", prof, catalog=path)[0], 0)
        # turn the fresh install into one made before the change
        p = json.loads((proj / wizard.PROFILE).read_text())
        p["modules"] = sorted(set(p["modules"]) - {"oxlint"} | {"anti_slop"})
        (proj / wizard.PROFILE).write_text(json.dumps(p, ensure_ascii=False))
        shutil.copytree(old, proj / ".agents/skills/install-anti-slop")
        if edited:
            (proj / ".agents/skills/install-anti-slop/SKILL.md").write_text("mine\n")
        q = proj / wizard.QUEUE
        q.write_text(q.read_text() + "- [ ] " + cat["retired"]["anti_slop"]["queue"] + "\n")
        return proj, path, prof

    def test_old_ids_map_to_the_successor(self):
        self.assertEqual(wizard.closure(["anti_slop"], CATALOG), {"oxlint"})
        self.assertNotIn("anti_slop", CATALOG["modules"])
        for mid, r in CATALOG["retired"].items():
            if not mid.startswith("_"):
                self.assertIn(r["replaced_by"], CATALOG["modules"], mid)
                self.assertNotIn(mid, CATALOG["modules"], mid)

    def test_rerun_swaps_the_old_skill_for_the_successor(self):
        proj, cat, prof = self.setup()
        self.assertEqual(wizard.project_modules(proj, CATALOG) & {"oxlint", "anti_slop"}, {"oxlint"})  # upgrade.py
        import serve  # the wizard shows the successor as installed and the old module in "Будет удалено"
        w = serve.Wizard(proj, json.loads(cat.read_text()))
        st = w.state()["installed"]
        self.assertIn("oxlint", st["modules"])
        self.assertEqual(st["retired"], ["anti_slop"])
        self.assertEqual(w.plan(st["modules"])["modules"], ["anti_slop"])
        code, out = run_apply("copy", proj, "--profile", prof, catalog=cat)
        self.assertEqual(code, 0, out)
        self.assertIn("REMOVE_MODULES anti_slop", out)
        self.assertFalse((proj / ".agents/skills/install-anti-slop").exists())
        queue = (proj / wizard.QUEUE).read_text()
        self.assertNotIn("anti-slop:", queue)
        self.assertIn("@cloudflare/oxlint-config@0.2.0", queue)
        mods = json.loads((proj / wizard.PROFILE).read_text())["modules"]
        self.assertIn("oxlint", mods)
        self.assertNotIn("anti_slop", mods)
        self.assertEqual(run_apply("doctor", proj, catalog=cat)[0], 0)

    def test_edited_old_skill_stays(self):
        proj, cat, prof = self.setup(edited=True)
        code, out = run_apply("copy", proj, "--core", catalog=cat)
        self.assertEqual(code, 0, out)
        self.assertIn("REMOVE_KEPT .agents/skills/install-anti-slop/", out)
        self.assertEqual((proj / ".agents/skills/install-anti-slop/SKILL.md").read_text(), "mine\n")
        self.assertIn("oxlint", json.loads((proj / wizard.PROFILE).read_text())["modules"])


class PlanningStep(unittest.TestCase):
    def install(self, answers, modules=(), d=None):
        d = d or tmp() / "p"
        prof = d.parent / ("prof-%d.json" % len(list(d.parent.glob("prof-*.json"))))
        prof.write_text(json.dumps({"modules": list(modules), "answers": answers}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        return d, out

    def gate(self, d):
        p = subprocess.run([sys.executable, "harness/ci.py", "--quick"], cwd=d, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def test_template_section_is_the_one_the_builtin_contract_generates(self):
        builtin = json.loads((TPL / wizard.PLANNING).read_text())
        self.assertIn(wizard.planning_section(builtin), (TPL / "AGENTS.md").read_text())
        step = next(s for s in CATALOG["steps"] if s["id"] == "planning")
        for o in step["options"]:
            c = wizard.planning_contract(CATALOG, o["id"])
            self.assertEqual(set(c), set(builtin), o["id"])
        grouped = [m for g in step["groups"] for m in g["modules"]]
        self.assertEqual(sorted(grouped), sorted(m for m, v in CATALOG["modules"].items() if v["step"] == "planning"))
        self.assertEqual(next(o for o in step["options"] if o["id"] == "openspec")["modules"], ["openspec"])

    def test_openspec_writes_its_contract_section_and_pinned_queue(self):
        d, out = self.install({"planning": "openspec"}, ["openspec", "grilling", "egm", "plannotator"])
        contract = json.loads((d / wizard.PLANNING).read_text())
        self.assertEqual(contract, wizard.planning_contract(CATALOG, "openspec"))
        agents = (d / "AGENTS.md").read_text()
        self.assertIn(wizard.planning_section(contract), agents)
        self.assertNotIn("tasks.py next", agents)
        self.assertEqual(agents.count(wizard.PLANNING_SECTION), 1)
        for line in ("навык `grilling`", "`/egm:egm-review <файл>`", "`plannotator-annotate`: запускай"):
            self.assertIn(line, agents)
        queue = (d / wizard.QUEUE).read_text()
        for needle in ("@fission-ai/openspec@2.2.0", "openspec init --tools none", "telemetry.enabled false",
                       "--branch v0.1.1", "dea7761de06ce5b51c177ebb9bba0469f24af5a4", "v0.29.7", "gh attestation verify",
                       "PLANNOTATOR_SHARE=disabled"):
            self.assertIn(needle, queue)
        for line in queue.splitlines():
            if "npm install" in line:
                self.assertIn("--ignore-scripts", line)
        self.assertNotIn("@latest", queue)
        self.assertNotIn("curl", queue)
        self.assertEqual(run_apply("doctor", d)[0], 0)
        code, out = self.gate(d)
        self.assertEqual(code, 0, out)
        self.assertIn("TASKS_SKIPPED no openspec/changes", out)  # before `openspec init` there is no backlog yet

    def test_no_framework_turns_the_backlog_rung_off(self):
        d, _ = self.install({"planning": "none"})
        self.assertIn("- Бэклог ворота не проверяют.", (d / "AGENTS.md").read_text())
        code, out = self.gate(d)
        self.assertEqual(code, 0, out)
        self.assertIn("TASKS_SKIPPED the planning contract has no validate command", out)

    def test_second_run_switches_the_framework_but_keeps_hand_edits(self):
        d, _ = self.install({"planning": "builtin"})
        self.assertEqual((d / wizard.PLANNING).read_bytes(), (TPL / wizard.PLANNING).read_bytes())
        run_apply("finish", d)
        _, out = self.install({"planning": "openspec"}, d=d)
        self.assertIn("PLANNING_OK", out)
        self.assertIn("PLANNING_AGENTS_OK", out)
        self.assertIn("openspec/changes/", (d / "AGENTS.md").read_text())
        mine = json.loads((d / wizard.PLANNING).read_text())
        mine["validate"] = "make backlog-check"
        (d / wizard.PLANNING).write_text(json.dumps(mine))
        _, out = self.install({"planning": "none"}, d=d)
        self.assertIn("PLANNING_KEPT", out)
        self.assertEqual(json.loads((d / wizard.PLANNING).read_text())["validate"], "make backlog-check")
        self.assertEqual(json.loads((d / (wizard.PLANNING + ".wizard-new")).read_text())["framework"], "none")

    def test_plugin_modules_are_pinned_and_audited(self):
        for mid, mod in _REAL["modules"].items():
            p = mod.get("plugin")
            if p:
                self.assertRegex(p["commit"], r"^[0-9a-f]{40}$", mid)
                self.assertTrue(p["tag"] and p["verdict"] in ("APPROVE", "CAUTION"), mid)
                if p["verdict"] == "CAUTION":
                    self.assertTrue(p.get("approved"), mid)
                if p.get("baseline"):
                    self.assertTrue((ROOT / p["baseline"]).is_file(), p["baseline"])

    def test_ci_installs_openspec_only_with_that_framework(self):
        """The gate calls `openspec validate` under the OpenSpec framework: CI must install the pinned CLI
        then, and skip it (and Node) for the built-in framework."""
        text = (TPL / ".github/workflows/gate.yml").read_text()
        lines = text.splitlines()
        detect = lines[lines.index("        id: planning") + 1].split("run: ", 1)[1]
        step = text[text.index("- name: OpenSpec CLI"):text.index("- name: Ворота")]
        self.assertIn("if: ${{ steps.planning.outputs.openspec == 'true' }}", step)
        self.assertIn("npm install -g --ignore-scripts @fission-ai/openspec@2.2.0", step)
        self.assertIn('OPENSPEC_TELEMETRY: "0"', step)
        self.assertIn("telemetry.enabled false", step)
        self.assertNotIn("@latest", step)
        self.assertIn("steps.planning.outputs.openspec == 'true'", next(l for l in lines if "hashFiles('package.json')" in l))
        self.assertLess(text.index("id: planning"), text.index("uses: actions/setup-node"))

        def detected(answers, modules=()):
            d, _ = self.install(answers, list(modules))
            out = d / "gh_output"
            subprocess.run(["bash", "-c", detect], cwd=d, check=True, env={**os.environ, "GITHUB_OUTPUT": str(out)})
            return out.read_text().strip()

        self.assertEqual(detected({"planning": "openspec"}, ["openspec"]), "openspec=true")
        self.assertEqual(detected({"planning": "builtin"}), "openspec=false")


class SkillsStep(unittest.TestCase):
    NEW = ("pr", "codebase_design", "improve_architecture", "retro", "prototype", "handoff", "before_and_after",
           "risky_changes", "pr_review_canvas")

    def test_step_groups_cover_its_modules_and_base_skills_stay_selectable(self):
        step = next(s for s in CATALOG["steps"] if s["id"] == "skills")
        grouped = [m for g in step["groups"] for m in g["modules"]]
        self.assertEqual(sorted(grouped), sorted(m for m, v in CATALOG["modules"].items() if v["step"] == "skills"))
        for m in ("stow", "postgres", "deploy", "domain_modeling", "loop_me", "show_me", "claude_handoff", "reverse_engineer", *self.NEW):
            self.assertIn(m, grouped)
        names = [e["name"] for v in _REAL["modules"].values() for e in v.get("external", [])]
        self.assertEqual(len(names), len(set(names)))  # one folder name per skill in .agents/skills
        tpl_skills = {p.name for p in (TPL / ".agents/skills").iterdir() if p.is_dir()}
        self.assertFalse(set(names) & tpl_skills)

    def test_new_skills_are_pinned_audited_and_pull_their_dependencies(self):
        for mid in self.NEW:
            for e in _REAL["modules"][mid]["external"]:
                self.assertRegex(e["commit"], r"^[0-9a-f]{40}$", e["name"])
        self.assertEqual(wizard.closure(["improve_architecture"], CATALOG),
                         {"improve_architecture", "codebase_design", "grilling", "domain_modeling"})
        self.assertEqual([e["name"] for e in _REAL["modules"]["retro"]["external"]], ["retro", "writing-for-agents"])
        for name in ("handoff", "before-and-after"):
            self.assertTrue((ROOT / "wizard/audits" / (name + ".baseline.yaml")).is_file(), name)

    def test_pr_review_canvas_is_off_by_default_and_warns_about_tmp(self):
        m = _REAL["modules"]["pr_review_canvas"]
        self.assertFalse(m["default"])
        for needle in ("всю /tmp", "8432", "127.0.0.1", "mktemp -d", "--directory"):
            self.assertIn(needle, m["note"])

    def test_agent_browser_is_queued_pinned_without_npm_or_curl(self):
        d = tmp() / "p"
        prof = d.parent / "s.json"
        prof.write_text(json.dumps({"modules": list(self.NEW)}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        queue = (d / wizard.QUEUE).read_text()
        for needle in ("brew install agent-browser", "v0.45.0", "shasum -a 256", "agent-browser install"):
            self.assertIn(needle, queue)
        self.assertNotIn("curl", queue)
        self.assertNotIn("npm install", queue)
        self.assertEqual(run_apply("doctor", d)[0], 0)
        self.assertIn("`.agents/skills/pr/`", (d / ".agents/skills/piv-create-pr/SKILL.md").read_text())


class SecurityStep(unittest.TestCase):
    def test_step_offers_its_modules_and_the_skill_gate_is_pinned(self):
        step = next(s for s in CATALOG["steps"] if s["id"] == "security")
        self.assertEqual(sorted(step["modules"]), sorted(m for m, v in CATALOG["modules"].items() if v["step"] == "security"))
        gate = (TPL / ".agents/skills/skillspector/scripts/skill-gate.sh").read_text()
        version = re.search(r'^PINNED_VERSION="(\d+\.\d+\.\d+)"', gate, re.M).group(1)
        self.assertIn(version, step["sub"])
        for f in (ROOT / "install.sh", TPL / ".agents/skills/skillspector/SKILL.md"):
            self.assertIn("skillspector.git@v" + version, f.read_text(), f.name)
        for e in _REAL["modules"]["cyber_skills"]["external"]:
            self.assertTrue(e["path"].startswith("skills/") and not e["name"].startswith(("testing-", "exploiting-")), e["name"])

    def test_scanners_switch_the_gate_rungs_on_keep_hand_edits_and_queue_pinned_installs(self):
        d = tmp() / "p"
        prof = d.parent / "s.json"
        prof.write_text(json.dumps({"modules": ["scanners", "cyber_skills"]}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        cfg = json.loads((d / wizard.HARNESS_CONFIG).read_text())
        self.assertEqual({k: cfg[k] for k in ("secrets", "deps")}, CATALOG["modules"]["scanners"]["gate"])
        self.assertIn("--redact", cfg["secrets"])
        queue = (d / wizard.QUEUE).read_text()
        for needle in ("v8.30.1", "v2.7.1", "shasum -a 256", "brew install gitleaks osv-scanner", "osv-scanner.toml", "llm-guard"):
            self.assertIn(needle, queue)
        self.assertNotIn("curl", queue)
        self.assertEqual(run_apply("doctor", d)[0], 0)
        # a second run keeps a rung command the project set itself
        cfg["secrets"] = "gitleaks git --redact ."
        (d / wizard.HARNESS_CONFIG).write_text(json.dumps(cfg))
        self.assertEqual(run_apply("copy", d, "--profile", prof)[0], 0)
        self.assertEqual(json.loads((d / wizard.HARNESS_CONFIG).read_text())["secrets"], "gitleaks git --redact .")
        # without the module the rungs stay off
        e = tmp() / "core"
        self.assertEqual(run_apply("copy", e, "--core")[0], 0)
        self.assertEqual((e / wizard.HARNESS_CONFIG).read_bytes(), (TPL / wizard.HARNESS_CONFIG).read_bytes())

    def test_ci_installs_the_scanners_pinned_and_checked(self):
        text = (TPL / ".github/workflows/gate.yml").read_text()
        for needle in ("gitleaks/releases/download/v8.30.1/", "osv-scanner/releases/download/v2.7.1/", "sha256sum -c -", "GITHUB_PATH"):
            self.assertIn(needle, text)
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
        self.assertNotRegex(code, r"\|\s*(ba)?sh\b")
        self.assertLess(text.index("sha256sum -c -"), text.index("tar -xzf"))


class ModuleRemoval(unittest.TestCase):
    """Phase 3: a second run with a smaller profile removes the dropped modules, keeps what the human edited."""

    def test_smaller_profile_removes_modules_end_to_end(self):
        s = Sandbox(); d = s.target()
        big, small = s.tmp / "big.json", s.tmp / "small.json"
        big.write_text(json.dumps({"modules": ["manager", "trace", "context7", "scanners"]}))
        small.write_text(json.dumps({"modules": ["goalbuddy"]}))
        code, out = s.run("--profile", str(big), cwd=d)
        self.assertEqual(code, 0, out)
        self.assertIn("context7", json.loads((d / ".mcp.json").read_text())["mcpServers"])
        self.assertEqual(json.loads((d / wizard.HARNESS_CONFIG).read_text())["secrets"], CATALOG["modules"]["scanners"]["gate"]["secrets"])
        manifest = json.loads((d / wizard.PROFILE).read_text())["files"]
        self.assertIn(".agents/skills/manager/SKILL.md", manifest)
        (d / ".agents/skills/crew/SKILL.md").write_text("моя версия навыка\n")  # edited: the whole skill stays
        before = snapshot(d)

        code, out = s.run("--profile", str(small), "--dry-run", cwd=d)
        self.assertEqual(code, 0, out)
        self.assertIn("REMOVE_MODULES context7, manager, scanners, trace", out)
        self.assertIn("REMOVE .agents/skills/manager/", out)
        self.assertIn("REMOVE .agents/hooks/trace.py", out)
        self.assertIn("REMOVE_MCP context7", out)
        self.assertIn("REMOVE_GATE secrets", out)
        self.assertIn("REMOVE_KEPT .agents/skills/crew/", out)
        self.assertIn("MACHINE_KEPT", out)
        self.assertIn("DRY_RUN", out)
        self.assertEqual(snapshot(d), before)

        code, out = s.run("--profile", str(small), cwd=d)
        self.assertEqual(code, 0, out)
        self.assertIn("REMOVE_OK", out)
        self.assertIn("DOCTOR_OK", out)
        self.assertIn("DOCTOR_NOTE .agents/skills/crew/", out)
        self.assertIn("brew uninstall gitleaks", out)  # global programs: a hint, never an uninstall
        for gone in (".agents/skills/manager", ".agents/commands/crew.md", ".agents/agents/developer.md", ".agents/scripts/crew.py",
                     ".agents/hooks/trace.py", ".agents/skills/stack-check", ".agents/scripts/context7_headers.py"):
            self.assertFalse((d / gone).exists() or (d / gone).is_symlink(), gone)
        self.assertEqual((d / ".agents/skills/crew/SKILL.md").read_text(), "моя версия навыка\n")
        self.assertTrue((d / ".agents/skills/goalbuddy/SKILL.md").is_file())
        self.assertTrue((d / ".agents/skills/kickoff/SKILL.md").is_file())  # core
        self.assertTrue((d / ".agents/agents").is_dir())
        settings = json.loads((d / ".claude/settings.json").read_text())  # valid JSON
        self.assertNotIn("trace.py", json.dumps(settings))
        self.assertNotIn("crew.py", json.dumps(settings))
        self.assertIn("pre_tool_use_secrets.py", json.dumps(settings))
        self.assertNotIn("context7", json.loads((d / ".mcp.json").read_text())["mcpServers"])
        self.assertEqual(json.loads((d / wizard.HARNESS_CONFIG).read_text())["secrets"], "")
        index = (d / ".agents/skills/INDEX.md").read_text()
        self.assertNotIn("| `manager` |", index)
        self.assertIn("| `crew` |", index)  # kept skill keeps its row
        self.assertNotIn("/manager <цель>", (d / "AGENTS.md").read_text())
        prof = json.loads((d / wizard.PROFILE).read_text())
        self.assertEqual(prof["modules"], ["goalbuddy"])
        self.assertEqual([k["path"] for k in prof["kept"]], [".agents/skills/crew/"])
        self.assertNotIn(".agents/skills/manager/SKILL.md", prof["files"])
        self.assertFalse((d / wizard.JOURNAL).exists() or (d / wizard.BACKUP).exists())
        self.assertIn(".agents/skills/manager/SKILL.md", wizard.upgrade_view(d)[0])  # upgrade does not bring it back
        code, out = s.run("--doctor", cwd=d)
        self.assertEqual(code, 0, out)

    def test_failed_doctor_after_removal_puts_everything_back(self):
        s = Sandbox(); d = s.target()
        big, small = s.tmp / "big.json", s.tmp / "small.json"
        big.write_text(json.dumps({"modules": ["manager", "trace"]}))
        small.write_text(json.dumps({"modules": []}))
        self.assertEqual(s.run("--profile", str(big), cwd=d)[0], 0)
        with open(d / "AGENTS.md", "a") as f:  # the human's own line names a skill of the module to remove
            f.write("\nПеред большой задачей skill `manager`.\n")
        before = snapshot(d)
        code, out = s.run("--profile", str(small), cwd=d)
        self.assertNotEqual(code, 0, out)
        self.assertIn("DOCTOR_FAIL AGENTS.md называет manager", out)
        self.assertIn("ROLLBACK_OK", out)
        self.assertEqual(snapshot(d), before)

    def test_core_keeps_modules_and_edited_settings_lose_only_removed_entries(self):
        d = tmp() / "p"
        prof = d.parent / "m.json"
        prof.write_text(json.dumps({"modules": ["manager", "trace"]}))
        run_apply("copy", d, "--profile", prof)
        run_apply("finish", d)
        code, out = run_apply("copy", d, "--core")  # --no-wizard never removes
        self.assertIn("KEEP_INSTALLED", out)
        self.assertNotIn("REMOVE_", out)
        self.assertEqual(json.loads((d / wizard.PROFILE).read_text())["modules"], ["manager", "trace"])
        run_apply("finish", d)
        (d / ".claude/settings.json").write_text((d / ".claude/settings.json").read_text().replace('"deny": [', '"deny": [\n      "Read(mine)",'))
        prof.write_text(json.dumps({"modules": ["manager"]}))
        code, out = run_apply("copy", d, "--profile", prof)
        self.assertEqual(code, 0, out)
        self.assertIn("REMOVE_PRUNED .claude/settings.json", out)
        text = (d / ".claude/settings.json").read_text()
        self.assertIn("Read(mine)", text)
        self.assertNotIn("trace.py", text)
        self.assertIn("crew.py", text)
        self.assertFalse((d / ".agents/hooks/trace.py").exists())
        self.assertEqual(run_apply("doctor", d)[0], 0)

    def test_edited_single_file_stays_and_shared_files_are_never_planned(self):
        d = tmp() / "p"
        prof = d.parent / "m.json"
        prof.write_text(json.dumps({"modules": ["manager", "trace"]}))
        run_apply("copy", d, "--profile", prof)
        run_apply("finish", d)
        (d / ".agents/hooks/trace.py").write_text("# мой трейс\n")
        old = wizard.closure(["manager", "trace"], CATALOG)
        plan = wizard.removal_plan(d, old, set(), CATALOG, json.loads((d / wizard.PROFILE).read_text())["files"])
        self.assertIn(".agents/hooks/trace.py", [k["path"] for k in plan["kept"]])
        for rel in plan["delete"]:
            self.assertIn(wizard.owner(rel, CATALOG), {"manager", "trace"}, rel)  # never core, never a kept module

    def test_installer_mcp_entries_are_the_ones_install_sh_writes(self):
        text = (ROOT / "install.sh").read_text()
        for mid, servers in wizard.INSTALLER_MCP.items():
            self.assertIn(mid, CATALOG["modules"])
            for entries in servers.values():
                for e in entries:
                    self.assertIn(e["url"], text)
                    self.assertIn(e.get("headersHelper", e.get("headers", {}).get("Authorization", "")), text)

    def test_server_plan_lists_what_goes(self):
        s = Sandbox(); d = s.target()
        prof = s.tmp / "m.json"
        prof.write_text(json.dumps({"modules": ["manager"]}))
        self.assertEqual(s.run("--profile", str(prof), cwd=d)[0], 0)
        srv = Server()
        p, url = srv.start(s, d)
        code, plan = srv.request(url, "/api/plan", {"modules": []})
        self.assertEqual(code, 200, plan)
        self.assertEqual(plan["modules"], ["manager"])
        self.assertIn(".agents/skills/manager/ (файлов:", " ".join(plan["paths"]))
        self.assertNotIn("delete", plan)
        self.assertEqual(srv.request(url, "/api/plan", {"modules": ["nope"]})[0], 400)
        self.assertTrue((d / ".agents/skills/manager/SKILL.md").is_file())  # the plan only reads
