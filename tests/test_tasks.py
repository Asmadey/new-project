"""Tests for the backlog CLI (template/.agents/scripts/tasks.py, decision TD-001) and the docs it lives with.
Run: python3 -m unittest tests/test_tasks.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import fcntl, json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "template"
CLI = TPL / ".agents/scripts/tasks.py"


class Backlog(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve() / "docs"
        self.dir.mkdir()
        self.file = self.dir / "tasks.json"

    def cli(self, *args):
        p = subprocess.run([sys.executable, str(CLI), *args], capture_output=True, text=True,
                           env={**os.environ, "TASKS_FILE": str(self.file)})
        return p.returncode, p.stdout + p.stderr

    def add(self, title, *extra):
        code, out = self.cli("add", title, "--outcome", "user sees it", "--accept", "WHEN the user opens it THEN it works", "--check", "pytest -q", *extra)
        self.assertEqual(code, 0, out)
        return re.search(r"TASK_ADDED (T-\d+)", out).group(1)

    def test_add_list_next_and_dependency_order(self):
        a = self.add("schema", "--milestone", "M1")
        b = self.add("api", "--milestone", "M1", "--after", a)
        self.assertEqual((a, b), ("T-001", "T-002"))
        self.assertIn("TASK_NEXT T-001", self.cli("next")[1])
        self.cli("set", a, "status=doing")
        self.assertIn("TASK_NONE", self.cli("next")[1])
        self.assertIn("в работе: T-001", self.cli("next")[1])
        self.assertEqual(self.cli("set", a, "status=done", "pr=https://github.com/o/r/pull/1")[0], 0)
        self.assertIn("TASK_NEXT T-002", self.cli("next")[1])
        self.assertIn("| T-002 | M1 | todo | api | T-001 |", self.cli("list")[1])
        data = json.loads(self.file.read_text())
        self.assertEqual(data["tasks"][1]["depends_on"], ["T-001"])

    def test_accept_adds_a_scenario_to_an_existing_task_and_set_cannot(self):
        a = self.add("store")
        code, out = self.cli("accept", a, "WHEN storage is disabled THEN load returns an empty list")
        self.assertEqual((code, out.strip()), (0, "TASK_ACCEPT T-001 criteria=2"))
        task = json.loads(self.file.read_text())["tasks"][0]
        self.assertEqual(task["acceptance"], ["WHEN the user opens it THEN it works", "WHEN storage is disabled THEN load returns an empty list"])
        self.assertIn("TASKS_OK", self.cli("validate")[1])
        self.assertNotEqual(self.cli("set", a, "acceptance=WHEN a THEN b")[0], 0)

    def test_accept_refuses_non_scenarios_duplicates_unknown_and_closed_tasks(self):
        a = self.add("x")
        for args, text in ((("accept", a, "it should work"), "не сценарий"),
                           (("accept", a, "WHEN the user opens it THEN it works"), "уже есть"),
                           (("accept", "T-099", "WHEN a THEN b"), "нет задачи"), (("accept", a), "tasks.py accept")):
            code, out = self.cli(*args)
            self.assertNotEqual(code, 0, args); self.assertIn(text, out)
        self.cli("set", a, "status=done", "pr=commit abc1234")
        code, out = self.cli("accept", a, "WHEN a THEN b")
        self.assertNotEqual(code, 0); self.assertIn("уже done", out)
        self.assertEqual(len(json.loads(self.file.read_text())["tasks"][0]["acceptance"]), 1, "a refused change is not saved")

    def test_agents_md_names_accept_next_to_the_when_then_rule(self):
        line = next(l for l in (TPL / "AGENTS.md").read_text().splitlines() if "WHEN <условие> THEN" in l)
        self.assertIn("tasks.py accept", line)
        self.assertIn("accept <id>", CLI.read_text().split('"""')[1])

    def test_done_needs_evidence_and_blocked_needs_a_reason(self):
        a = self.add("x")
        code, out = self.cli("set", a, "status=done")
        self.assertNotEqual(code, 0); self.assertIn("done без pr", out)
        code, out = self.cli("set", a, "status=blocked")
        self.assertNotEqual(code, 0); self.assertIn("blocked без notes", out)
        self.assertEqual(json.loads(self.file.read_text())["tasks"][0]["status"], "todo", "a refused change is not saved")

    def test_task_without_acceptance_or_check_is_refused(self):
        code, out = self.cli("add", "vague", "--outcome", "something")
        self.assertNotEqual(code, 0)
        self.assertFalse(self.file.exists())

    def test_validate_catches_broken_hand_edits(self):
        self.add("a"); self.add("b")
        data = json.loads(self.file.read_text())
        data["tasks"][0]["depends_on"] = ["T-002"]; data["tasks"][1]["depends_on"] = ["T-001"]
        data["tasks"][1]["status"] = "finished"
        data["tasks"].append(dict(data["tasks"][0]))
        self.file.write_text(json.dumps(data))
        code, out = self.cli("validate")
        self.assertEqual(code, 1)
        self.assertIn("цикл зависимостей", out)
        self.assertIn("T-002: status", out)
        self.assertIn("T-001: id повторяется", out)

    def test_acceptance_must_be_a_when_then_scenario(self):
        code, out = self.cli("add", "x", "--outcome", "o", "--accept", "it works", "--check", "k")
        self.assertNotEqual(code, 0); self.assertIn("WHEN", out); self.assertIn("THEN", out)
        self.assertFalse(self.file.exists(), "a refused task is not saved")
        code, out = self.cli("add", "x", "--outcome", "o", "--accept", "WHEN the cart is empty THEN checkout is disabled",
                             "--accept", "it also works", "--check", "k")
        self.assertNotEqual(code, 0); self.assertIn("№2", out)
        a = self.add("y")
        data = json.loads(self.file.read_text()); data["tasks"][0]["acceptance"].append("ok")
        self.file.write_text(json.dumps(data))
        code, out = self.cli("validate")
        self.assertEqual(code, 1); self.assertIn("%s: критерий №2" % a, out)

    def test_second_writer_is_refused_not_merged(self):
        self.add("a")
        before = self.file.read_text()
        with open(self.dir / ".tasks.lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            code, out = self.cli("add", "b", "--outcome", "o", "--accept", "WHEN a THEN b", "--check", "k")
        self.assertEqual(code, 3, out); self.assertIn("TASKS_BUSY", out); self.assertIn("SQLite", out)
        self.assertEqual(self.file.read_text(), before)
        self.assertEqual(self.cli("validate")[0], 0, "readers are not blocked by the writer lock")

    def test_gate_turns_red_on_a_broken_backlog(self):
        proj = self.dir.parent
        for rel in ("harness/ci.py", "harness/harness.config.json", "harness/floor.json", ".agents/scripts/tasks.py"):
            (proj / rel).parent.mkdir(parents=True, exist_ok=True)
            (proj / rel).write_text((TPL / rel).read_text())
        self.file.write_text('{"schema": 1, "tasks": [{"id": "T-1"}]}')
        p = subprocess.run([sys.executable, str(proj / "harness/ci.py"), "--quick"], capture_output=True, text=True, cwd=proj)
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn("GATE_FAILED: tasks", p.stdout)
        self.file.write_text((TPL / "docs/tasks.json").read_text())
        p = subprocess.run([sys.executable, str(proj / "harness/ci.py"), "--quick"], capture_output=True, text=True, cwd=proj)
        self.assertEqual(p.returncode, 0, p.stdout); self.assertIn("TASKS_OK tasks=0", p.stdout)


class Docs(unittest.TestCase):
    DOCS = ("SPEC.md", "ROADMAP.md", "PLAN.md", "PROGRESS.md", "DECISIONS.md")

    def test_every_doc_carries_fill_and_update_rules_and_is_indexed(self):
        index = (TPL / "docs/README.md").read_text()
        for name in self.DOCS:
            text = (TPL / "docs" / name).read_text()
            self.assertIn("Как заполнять:", text, name)
            self.assertIn("Когда обновлять:", text, name)
            self.assertIn("`%s`" % name, index, name)
        self.assertIn("`tasks.json`", index)
        architecture = (TPL / "ARCHITECTURE.md").read_text()  # lives in the project root, indexed like the rest
        self.assertIn("Как заполнять:", architecture); self.assertIn("Когда обновлять:", architecture)
        self.assertIn("`ARCHITECTURE.md` (в корне проекта)", index)

    def test_design_file_sits_in_the_project_root_like_the_tool_convention_and_is_indexed(self):
        # Claude Code has no rule for it; the Google DESIGN.md spec tools (impeccable, Stitch) look in the root first.
        self.assertFalse((TPL / "docs/design.md").exists())
        text = (TPL / "DESIGN.md").read_text()
        self.assertIn("Как заполнять:", text); self.assertIn("Когда обновлять:", text)
        self.assertIn("`DESIGN.md` (в корне проекта)", (TPL / "docs/README.md").read_text())

    def test_td_001_records_the_backlog_decision(self):
        text = (TPL / "docs/DECISIONS.md").read_text()
        block = text[text.index("## TD-001"):]
        for field in ("**Статус:** active", "**Причина:**", "**Ограничение:** один процесс записи", "**Пересмотр:**", "**Кандидат:** SQLite с транзакциями"):
            self.assertIn(field, block)

    def test_html_comments_in_docs_are_not_nested(self):
        # A "<!--" inside a comment closes nothing and the next "-->" ends the rules early.
        for f in sorted([*(TPL / "docs").glob("*.md"), TPL / "DESIGN.md"]):
            text, pos = f.read_text(), 0
            while True:
                start = text.find("<!--", pos)
                if start < 0:
                    break
                end = text.find("-->", start + 4)
                self.assertGreater(end, 0, "%s: unclosed comment" % f.name)
                self.assertNotIn("<!--", text[start + 4:end], "%s: nested comment at %d" % (f.name, start))
                pos = end + 3

    def test_every_plan_lives_in_docs_plan(self):
        plan = (TPL / "docs/PLAN.md").read_text()
        for section in ("## Веха", "## Планы задач", "## Оркестровка"):
            self.assertIn(section, plan)
        writer = (TPL / ".agents/skills/piv-plan-implementation/SKILL.md").read_text()
        reader = (TPL / ".agents/skills/piv-implement/SKILL.md").read_text()
        self.assertIn("<!-- plan:T-007 start -->", writer)
        self.assertIn("<!-- plan:$ARGUMENTS start -->", reader)
        self.assertNotIn("**Filename**: `.claude/plans/", writer)
        own = [TPL / "AGENTS.md", *(TPL / ".agents/skills").glob("*.md"), *(TPL / "docs").glob("*.md"),
               *[f for f in (TPL / ".agents/skills").glob("*/SKILL.md") if f.parent.name not in ("code-reviewer", "unlazy")]]
        for f in own:
            for line in f.read_text().splitlines():
                if ".claude/plans" in line:
                    self.assertRegex(line, r"не `\.claude/plans/`|ни `\.claude/plans/`|no `\.claude/plans/`|называет `\.claude/plans/`|а не `\.claude/plans/`",
                                     "%s still points plans elsewhere: %s" % (f.name, line))

    def test_design_doc_is_the_only_home_for_design(self):
        # Owner's decision: everything about design, token values included, lives in DESIGN.md.
        text = (TPL / "DESIGN.md").read_text()
        # The file starts with the author's design system (YAML tokens first, as the DESIGN.md spec wants),
        # then the project's own sections; the fill rules sit right after the YAML.
        self.assertTrue(text.startswith("---\n"), "YAML front matter must be the first thing in the file")
        head = text[:text.index("\n---\n", 4)]
        for key in ("colors:", "typography:", "rounded:", "spacing:"):
            self.assertIn(key, head)
        self.assertLess(text.index("Правила файла"), text.index("# Product design system"))
        for section in ("## 14. Этот проект", "### Контракт контраста", "### Экраны и состояния", "## Решения", "## Открытые вопросы"):
            self.assertIn(section, text)
        own = [TPL / "AGENTS.md", *(TPL / ".agents/skills").glob("*.md"), *(TPL / "docs").glob("*.md"), TPL / "DESIGN.md",
               TPL / ".agents/skills/kickoff/SKILL.md", *(TPL / ".agents/agents").glob("*.md")]
        for f in own:
            for line in f.read_text().splitlines():
                if "style-lock" in line:
                    self.assertRegex(line, r"не заводит|не заводить|вместо `\.tastemaker/style-lock\.md`",
                                     "%s treats style-lock as a design home: %s" % (f.name, line))

    def test_adr_is_a_td_record_not_a_second_decision_home(self):
        # domain-modeling would create docs/adr/NNNN-*.md; the base keeps one decision log instead.
        self.assertFalse((TPL / "docs/adr").exists())
        agents = (TPL / "AGENTS.md").read_text()
        self.assertIn("ADR это запись TD-NNN в `docs/DECISIONS.md`", agents)
        self.assertIn("дорого отменить; без контекста оно неочевидно", (TPL / "docs/DECISIONS.md").read_text())
        self.assertIn("`GLOSSARY.md` (в корне проекта)", (TPL / "docs/README.md").read_text())
        own = [TPL / "AGENTS.md", *(TPL / ".agents/skills").glob("*.md"), *(TPL / "docs").glob("*.md")]
        for f in own:
            for line in f.read_text().splitlines():
                if "docs/adr" in line:
                    self.assertRegex(line, r"не файл в `docs/adr/`|не заводим", "%s points decisions to docs/adr: %s" % (f.name, line))

    def test_stack_check_runs_after_the_stack_is_chosen_and_never_guesses_versions(self):
        cmd = (TPL / ".agents/skills/stack-check/SKILL.md").read_text()
        for needle in ("mcp__context7__resolve-library-id", "mcp__context7__query-docs", "STACK_CHECK_SKIPPED", "по памяти"):
            self.assertIn(needle, cmd)
        self.assertIn("/stack-check", (TPL / ".agents/skills/kickoff/SKILL.md").read_text())
        self.assertIn("## Версии стека", (TPL / "ARCHITECTURE.md").read_text())
        allow = json.loads((TPL / ".claude/settings.json").read_text())["permissions"]["allow"]
        self.assertIn("mcp__context7__resolve-library-id", allow); self.assertIn("mcp__context7__query-docs", allow)
        self.assertIn("`CONTEXT7_API_KEY`", cmd)
        for f in (ROOT / "install.sh", *TPL.rglob("*.md"), *TPL.rglob("*.json")):
            for m in re.finditer(r"Bearer\s+(\S+)", f.read_text(errors="ignore")):
                self.assertTrue(m.group(1).startswith(("${", "YOUR_", "<", "$", "token", "{")), "%s: a literal bearer token: %s" % (f.name, m.group(1)[:6]))

    def test_phase_5_ends_with_a_readme_step_and_creates_no_license_by_default(self):
        kickoff = (TPL / ".agents/skills/kickoff/SKILL.md").read_text()
        section = kickoff[kickoff.index("## Phase 5: the order matters"):kickoff.index("## Phase 7")]
        step = next(l for l in section.splitlines() if l.startswith("6. README last"))
        for needle in ("first push to GitHub", "PRD", "ARCHITECTURE.md", "AGENTS.md", "the human approves",
                       "same PR", "Do not create `LICENSE` or `SECURITY.md` by default"):
            self.assertIn(needle, step)
        self.assertLess(section.index("5. Only then protection"), section.index("6. README last"))
        for name in ("README.md", "LICENSE", "SECURITY.md"):
            self.assertFalse((TPL / name).exists(), "%s must not ship in the template: a project writes its own" % name)

    def test_acceptance_scenarios_feed_qa_the_reviewer_and_the_living_spec(self):
        read = lambda rel: (TPL / rel).read_text()
        self.assertIn("**WHEN**", read("docs/SPEC.md")); self.assertIn("**THEN**", read("docs/SPEC.md"))
        self.assertIn("`docs/SPEC.md` обновляется в том же PR", read("AGENTS.md"))
        self.assertIn("## Phase 6: acceptance criteria are scenarios", read(".agents/skills/kickoff/SKILL.md"))
        for rel in (".agents/skills/qa/SKILL.md", ".agents/skills/qa/SKILL.md"):
            self.assertRegex(read(rel), r"WHEN.*goals.*THEN.*expect|WHEN.*`goals`.*THEN.*`expect`", rel)
        reviewer = read(".agents/agents/reviewer.md")
        self.assertIn("docs/SPEC.md", reviewer); self.assertIn("tasks.py show", reviewer)
        self.assertIn("docs/SPEC.md", read(".agents/skills/ship/SKILL.md"))
        self.assertIn("docs/SPEC.md", read(".agents/skills/next/SKILL.md"))

    def test_kickoff_asks_for_design_before_ui_code(self):
        kickoff = (TPL / ".agents/skills/kickoff/SKILL.md").read_text()
        row = next(l for l in kickoff.splitlines() if l.startswith("| 4b | Design |"))
        self.assertIn("Предоставьте design.md", row)
        self.assertLess(kickoff.index("| 4b | Design |"), kickoff.index("| 5 | Factory setup |"))
        for cmd in ("ui", "magic", "rn", "taste"):
            self.assertIn("DESIGN.md", (TPL / (".agents/skills/%s/SKILL.md" % cmd)).read_text(), cmd)

    def test_shipped_backlog_is_valid_and_empty(self):
        self.assertEqual(json.loads((TPL / "docs/tasks.json").read_text()), {"schema": 1, "tasks": []})


if __name__ == "__main__":
    unittest.main()
