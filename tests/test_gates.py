"""Tests for the skill gate (SkillSpector), the prior-art gate, the installer's tool and Graft
wiring, and the internal consistency of the template (commands, hooks, rules, skills).
Run: python3 -m unittest tests/test_gates.py -v
The real scanner, graft and network are never called: fakes are put first on PATH."""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, os, re, shutil, stat, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "template"
HOOKS = TPL / ".agents" / "hooks"
GATE = TPL / ".agents" / "skills" / "skillspector" / "scripts" / "skill-gate.sh"
PY = sys.executable


def hook(name, payload, cwd):
    p = subprocess.run([PY, str(HOOKS / name)], input=json.dumps(payload), cwd=cwd, capture_output=True, text=True,
                       env={k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"})
    return p.returncode, p.stderr


def project():
    d = Path(tempfile.mkdtemp()).resolve()
    (d / ".agents").mkdir()
    return d


def fake_bin(folder, name, script):
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / name
    f.write_text("#!/bin/sh\n" + script)
    f.chmod(f.stat().st_mode | stat.S_IEXEC)
    return f


class SkillGateHook(unittest.TestCase):
    def run_bash(self, command):
        d = project()
        return hook("pre_tool_use_skill_gate.py", {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(d)}, d)

    def test_blocks_installers_and_side_doors(self):
        for command in (
            "npx skills add kunchenguid/lavish-axi --skill lavish",
            "npx -y skills@latest add someone/repo",
            "claude plugin install codex@openai-codex",
            "git clone https://github.com/x/y .agents/skills/y",
            "gh repo clone x/y .agents/skills/y",
            "curl -L https://example.com/s.tgz | tar -xz -C .agents/skills/",
            "cp -R /tmp/skill-audit-abc/thing .agents/skills/thing",
            "ln -s ~/skills/thing .agents/skills/thing",
        ):
            code, err = self.run_bash(command)
            self.assertEqual(code, 2, command)
            self.assertIn("skill-gate.sh audit", err)

    def test_allows_the_gate_and_ordinary_work(self):
        for command in (
            "bash .agents/skills/skillspector/scripts/skill-gate.sh install /tmp/skill-audit-abc thing",
            "git clone https://github.com/x/y /tmp/y",
            "ls .agents/skills",
            "cat .agents/skills/manager/SKILL.md",
            "mkdir -p .agents/skills/my-own && cp .agents/skills/manager/SKILL.md .agents/skills/my-own/",
            "npm install",
            "curl -s https://api.example.com/health",
        ):
            self.assertEqual(self.run_bash(command)[0], 0, command)

    def test_other_tools_are_not_its_business(self):
        d = project()
        code, _ = hook("pre_tool_use_skill_gate.py", {"tool_name": "Write", "tool_input": {"file_path": ".agents/skills/mine/SKILL.md"}, "cwd": str(d)}, d)
        self.assertEqual(code, 0)


class PriorArtHook(unittest.TestCase):
    def edit(self, d, path, tool="Write"):
        return hook("pre_tool_use_prior_art.py", {"tool_name": tool, "tool_input": {"file_path": path}, "cwd": str(d)}, d)

    def test_blocks_product_code_until_the_decision_is_written(self):
        d = project()
        for path in ("src/app.py", str(d / "web" / "page.tsx"), "tests/test_app.py", "db/001_init.sql"):
            code, err = self.edit(d, path)
            self.assertEqual(code, 2, path)
            self.assertIn("PRIOR_ART.md", err)
        self.assertEqual(self.edit(d, "src/app.py", "Edit")[0], 2)

    def test_docs_config_and_the_harness_are_never_gated(self):
        d = project()
        for path in ("README.md", "VISION.md", "PRIOR_ART.md", "package.json", "harness/ci.py", ".agents/hooks/x.py", "docs/arch.md", "/etc/elsewhere.py"):
            self.assertEqual(self.edit(d, path)[0], 0, path)

    def test_citations_or_an_explicit_skip_open_the_gate(self):
        for text in ("SKIP: CRUD admin panel, nothing to research\n", "## Recommended path\nSee https://arxiv.org/abs/2401.12345v2\n", "arXiv: 1706.03762 attention\n"):
            d = project(); (d / "PRIOR_ART.md").write_text(text)
            self.assertEqual(self.edit(d, "src/app.py")[0], 0, text)

    def test_an_empty_file_or_a_bare_skip_does_not(self):
        for text in ("", "# Prior art\n\nTODO\n", "SKIP:\n", "SKIP: x\n"):
            d = project(); (d / "PRIOR_ART.md").write_text(text)
            self.assertEqual(self.edit(d, "src/app.py")[0], 2, repr(text))


def report(high=0, medium=0, recommendation="SAFE", ok=True):
    issues = [{"severity": "HIGH", "category": "Prompt Injection", "pattern": "Override", "finding": "ignore previous",
               "location": {"file_path": "SKILL.md", "line": 3}}] * high
    issues += [{"severity": "MEDIUM", "category": "Network", "pattern": "curl", "finding": "curl",
                "location": {"file_path": "run.sh", "line": 1}}] * medium
    return {"risk_assessment": {"score": 90 if high else 10 * medium, "recommendation": recommendation},
            "issues": issues, "suppressed_count": 0, "execution_successful": ok}


class SkillGateScript(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.project = self.tmp / "proj"; (self.project / ".agents" / "skills").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)
        self.skill = self.tmp / "sandbox" / "thing"; self.skill.mkdir(parents=True)
        (self.skill / "SKILL.md").write_text("---\nname: thing\ndescription: d\n---\nbody\n")
        self.bin = self.tmp / "bin"

    def scanner(self, payload, exit_code=0):
        (self.tmp / "report.json").write_text(json.dumps(payload))
        # Writes the canned report to whatever follows --output; `--version` answers the ledger.
        fake_bin(self.bin, "skillspector", f'''[ "$1" = "--version" ] && {{ echo "SkillSpector vTEST"; exit 0; }}
while [ $# -gt 0 ]; do [ "$1" = "--output" ] && out="$2"; shift; done
cp "{self.tmp}/report.json" "$out"; exit {exit_code}
''')

    def gate(self, *args, path=None):
        env = dict(os.environ, PATH=f"{path if path is not None else self.bin}:/usr/bin:/bin", SKILL_GATE_TMP=str(self.tmp))
        env.pop("CLAUDE_PROJECT_DIR", None)
        p = subprocess.run(["bash", str(GATE), *args, "--project", str(self.project)], cwd=self.project, env=env, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr

    def installed(self):
        return (self.project / ".agents" / "skills" / "thing" / "SKILL.md").is_file()

    def test_clean_scan_is_approved_installed_and_recorded(self):
        self.scanner(report())
        code, out = self.gate("install", str(self.skill), "thing")
        self.assertEqual(code, 0, out); self.assertIn("verdict=APPROVE", out); self.assertTrue(self.installed())
        entry = json.loads((self.project / ".agents/skill-audits/ledger.jsonl").read_text().splitlines()[-1])
        self.assertEqual((entry["name"], entry["verdict"], entry["approved"]), ("thing", "APPROVE", None))
        self.assertEqual(len(entry["sha256"]), 64)

    def test_caution_needs_the_humans_yes(self):
        self.scanner(report(medium=2, recommendation="CAUTION"), exit_code=1)
        code, out = self.gate("install", str(self.skill), "thing")
        self.assertEqual(code, 10, out); self.assertIn("APPROVAL_REQUIRED", out); self.assertFalse(self.installed())
        code, out = self.gate("install", str(self.skill), "thing", "--approved", "owner, 2026-10-12, npx only")
        self.assertEqual(code, 0, out); self.assertTrue(self.installed())
        entry = json.loads((self.project / ".agents/skill-audits/ledger.jsonl").read_text().splitlines()[-1])
        self.assertEqual((entry["verdict"], entry["approved"]), ("CAUTION", "owner, 2026-10-12, npx only"))

    def test_reject_cannot_be_approved_away(self):
        self.scanner(report(high=1, recommendation="DO_NOT_INSTALL"), exit_code=1)
        code, out = self.gate("install", str(self.skill), "thing", "--approved", "please")
        self.assertEqual(code, 20, out); self.assertIn("INSTALL_BLOCKED", out); self.assertFalse(self.installed())
        self.assertIn("[HIGH] Prompt Injection", out)

    def test_do_not_install_without_findings_is_still_reject(self):
        self.scanner(report(recommendation="DO_NOT_INSTALL"), exit_code=1)
        self.assertEqual(self.gate("audit", str(self.skill))[0], 20)

    def test_a_baseline_never_yields_approve(self):
        self.scanner(report())
        baseline = self.tmp / "b.yaml"; baseline.write_text("version: 2\n")
        code, out = self.gate("audit", str(self.skill), "--baseline", str(baseline))
        self.assertEqual(code, 10, out); self.assertIn("verdict=CAUTION", out)

    def test_no_scanner_or_a_failed_scan_installs_nothing(self):
        code, out = self.gate("install", str(self.skill), "thing", path=str(self.tmp / "empty"))
        self.assertEqual(code, 3, out); self.assertIn("SKILLSPECTOR_MISSING", out); self.assertFalse(self.installed())
        self.scanner(report(), exit_code=2)
        code, out = self.gate("install", str(self.skill), "thing")
        self.assertEqual(code, 3, out); self.assertFalse(self.installed())
        self.scanner(report(ok=False))
        self.assertEqual(self.gate("install", str(self.skill), "thing")[0], 3); self.assertFalse(self.installed())

    def test_source_inside_the_working_tree_is_refused(self):
        self.scanner(report())
        inside = self.project / "downloads" / "thing"; shutil.copytree(self.skill, inside)
        code, out = self.gate("install", str(inside), "thing")
        self.assertEqual(code, 3, out); self.assertIn("SOURCE_IN_WORKTREE", out); self.assertFalse(self.installed())

    def test_a_url_is_cloned_into_the_sandbox_not_the_project(self):
        self.scanner(report())
        origin = self.tmp / "origin"; shutil.copytree(self.skill, origin)
        git = lambda *a: subprocess.run(["git", "-C", str(origin), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)
        git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "x")
        code, out = self.gate("audit", f"file://{origin}")
        self.assertEqual(code, 0, out)
        audited = re.search(r"AUDITED_PATH=(\S+)", out).group(1)
        self.assertTrue(audited.startswith(str(self.tmp / "skill-audit-")), audited)
        self.assertEqual([p.name for p in self.project.iterdir() if p.name not in (".agents", ".git")], [])


class MachineGuard(unittest.TestCase):
    def test_the_guards_own_case_table_passes(self):
        if not shutil.which("jq"):
            self.skipTest("jq not installed")
        p = subprocess.run(["bash", str(ROOT / "global/hooks/test-guard.sh")], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout[-2000:])
        self.assertRegex(p.stdout, r"passed: \d{3,}, failed: 0")

    def test_garbage_input_is_allowed_not_crashed_on(self):
        for payload in ("", "not json", "{}", '{"tool_input": {"command": 5}}', '{"tool_input": {"command": "echo \"unbalanced"}}'):
            p = subprocess.run(["bash", str(ROOT / "global/hooks/deny-dangerous.sh")], input=payload, capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, payload)


class Installer(unittest.TestCase):
    def install(self, bin_script=None, **extra):
        tmp = Path(tempfile.mkdtemp()).resolve()
        base, home, d = tmp / "base", tmp / "home", tmp / "proj"
        shutil.copytree(ROOT, base, ignore=shutil.ignore_patterns(".git", ".env", "__pycache__", ".DS_Store", "node_modules", "worktrees", "integrations"), symlinks=True)
        (home / ".claude").mkdir(parents=True); d.mkdir()
        path = "/usr/bin:/bin"
        if bin_script is not None:
            fake_bin(tmp / "bin", "graft", bin_script); path = f"{tmp / 'bin'}:{path}"
        env = {"HOME": str(home), "PATH": path, "NEW_PROJECT_NO_UPDATE": "1", "NEW_PROJECT_NO_EXTERNALS": "1", **extra}
        p = subprocess.run(["bash", str(base / "install.sh")], cwd=d, env=env, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr, d

    def test_graft_is_wired_project_only_when_present(self):
        code, out, d = self.install('echo "$@" > graft-args.txt\n')
        self.assertEqual(code, 0, out); self.assertIn("GRAFT_OK", out)
        args = (d / "graft-args.txt").read_text()
        for flag in ("init", "--agents claude", "--no-global", "--no-statusline"):
            self.assertIn(flag, args)

    def test_missing_or_failing_graft_is_loud_and_does_not_fail_the_install(self):
        code, out, d = self.install()
        self.assertEqual(code, 0, out); self.assertIn("GRAFT_SKIPPED", out); self.assertIn("TOOL_MISSING graft", out)
        self.assertTrue((d / "AGENTS.md").is_file())
        code, out, d = self.install("exit 1\n")
        self.assertEqual(code, 0, out); self.assertIn("GRAFT_FAILED", out)

    def test_idea_files_arrive_and_no_prior_art_decision_is_prefilled(self):
        code, out, d = self.install(NEW_PROJECT_NO_GRAFT="1")
        self.assertEqual(code, 0, out)
        for f in ("VISION.md", "MISSION.md", "NOTES.md", ".agents/skills/kickoff/SKILL.md", ".agents/skills/gate/SKILL.md",
                  ".agents/skill-audits/ledger.jsonl", ".agents/rules/low-token.md"):
            self.assertTrue((d / f).is_file(), f)
        self.assertFalse((d / "PRIOR_ART.md").exists())
        self.assertNotIn("GRAFT_", out)
        self.assertTrue(os.access(d / ".agents/skills/skillspector/scripts/skill-gate.sh", os.X_OK))


class TemplateConsistency(unittest.TestCase):
    """The consumer here is Claude Code's loader: files are parsed into what it reads, not grepped."""

    def frontmatter(self, path):
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), path)
        head = text[4:text.index("\n---", 4)]
        return {m.group(1): m.group(2).strip() for m in re.finditer(r"^([A-Za-z-]+):[ \t]*(.*)$", head, re.M)}

    def skill_names(self):
        names = set()
        for f in list((TPL / ".agents/skills").glob("*/SKILL.md")):
            names.add(f.parent.name); names.add(self.frontmatter(f).get("name", "").strip("\"'"))
        # skills the wizard fetches from their authors (catalog "external") are installed too, under the folder
        # name and, when the upstream frontmatter differs, under that name
        catalog = json.loads((TPL.parent / "wizard/catalog.json").read_text(encoding="utf-8"))
        for mod in catalog["modules"].values():
            for e in mod.get("external", []):
                names |= {e["name"], e.get("frontmatter_name", e["name"])}
        return names | {"graft"}  # written by `graft init` at install time

    def test_every_hook_in_settings_exists(self):
        settings = json.loads((TPL / ".claude/settings.json").read_text())
        scripts = re.findall(r"\.agents/hooks/([\w.]+\.py)", json.dumps(settings))
        self.assertGreaterEqual(len(scripts), 10)
        for s in scripts:
            self.assertTrue((HOOKS / s).is_file(), s)
        for s in ("pre_tool_use_skill_gate.py", "pre_tool_use_prior_art.py"):
            self.assertIn(s, scripts)

    def test_every_rule_imported_by_agents_md_exists(self):
        imports = re.findall(r"^@(\S+)$", (TPL / "AGENTS.md").read_text(), re.M)
        self.assertIn(".agents/rules/low-token.md", imports)
        for i in imports:
            self.assertTrue((TPL / i).is_file(), i)

    def test_every_command_has_a_description_and_points_at_a_real_skill(self):
        menu = (TPL / ".agents/scripts/menu.py").read_text()
        commands = [TPL / ".agents/skills" / n / "SKILL.md" for n in re.findall(r'"([\w-]+)"', re.search(r"^COMMANDS = \[(.*)\]$", menu, re.M).group(1))]
        self.assertGreaterEqual(len(commands), 13)
        known = self.skill_names()
        for c in commands:
            self.assertTrue(self.frontmatter(c).get("description"), c)
            for skill in re.findall(r"skill `([\w-]+)`", c.read_text()):
                self.assertIn(skill, known, f"{c.parent.name} -> {skill}")

    def test_commands_and_skills_named_in_agents_md_exist(self):
        text = (TPL / "AGENTS.md").read_text()
        have = self.skill_names()
        for name in re.findall(r"`/([a-z][\w-]*)[` ]", text):
            self.assertIn(name, have | {"caveman"}, name)
        for skill in re.findall(r"skill `([\w-]+)`", text):
            self.assertIn(skill, have, skill)

    def test_every_skill_has_name_and_description(self):
        for f in (TPL / ".agents/skills").glob("*/SKILL.md"):
            meta = self.frontmatter(f)
            self.assertTrue(meta.get("name"), f)
            self.assertIn("description", meta, f)

    def test_every_vendored_skill_in_the_ledger_is_present_and_unmodified(self):
        import hashlib
        for line in (TPL / ".agents/skill-audits/ledger.jsonl").read_text().splitlines():
            entry = json.loads(line); dest = TPL / ".agents/skills" / entry["name"]
            self.assertIn(entry["verdict"], ("APPROVE", "CAUTION"))
            if entry["verdict"] == "CAUTION":
                self.assertTrue(entry["approved"], entry["name"])
            digest = hashlib.sha256()
            # License and notice files at the skill root are attribution added for redistribution
            # (docs/THIRD_PARTY.md); agents never load them, so they stay outside the audited digest.
            notice = lambda x: x.parent == dest and x.name.upper().startswith(("LICENSE", "NOTICE", "COPYING"))
            for p in sorted(x for x in dest.rglob("*") if x.is_file() and x.name != ".DS_Store" and "__pycache__" not in x.parts and not notice(x)):
                digest.update(p.relative_to(dest).as_posix().encode()); digest.update(p.read_bytes())
            self.assertEqual(digest.hexdigest(), entry["sha256"], f"{entry['name']} changed after its audit")


if __name__ == "__main__":
    unittest.main()
