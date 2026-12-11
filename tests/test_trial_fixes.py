"""Regression tests for the defects the live trial run found in the base (base-trial TRIAL_LOG):
phase 5 order, the two-stage protected paths, the js-ts preset files, the lowercase QA scenario
names and the Kickoff table in NOTES.md. (The secrets hook has tests/test_secrets_hook.py.)
Run: python3 -m unittest tests/test_trial_fixes.py -v"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.dirname(__file__)); import _tmproot  # noqa: E402,F401  one temp root per run
import json, re, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TPL = ROOT / "template"
KICKOFF = (TPL / ".agents/skills/kickoff/SKILL.md").read_text(encoding="utf-8")


def phase_5():
    return KICKOFF[KICKOFF.index("## Phase 5: the order matters"):KICKOFF.index("## Phase 6")]


class Phase5Order(unittest.TestCase):
    def test_the_first_commit_comes_before_the_mutation_run_and_protection(self):
        s = phase_5()
        commit, prove, protect = (s.index(x) for x in ("First commit", "Prove the gate", "Only then protection"))
        self.assertLess(commit, prove, "mutations/run.py refuses an uncommitted tree: commit first")
        self.assertLess(prove, protect)

    def test_mutation_runner_really_needs_the_commit_the_text_asks_for(self):
        d = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=d, check=True)
        (d / "harness").mkdir()
        for f in ("ci.py", "harness.config.json", "floor.json"):
            (d / "harness" / f).write_text((TPL / "harness" / f).read_text())
        (d / "harness/mutations").mkdir()
        (d / "harness/mutations/run.py").write_text((TPL / "harness/mutations/run.py").read_text())
        (d / "harness/mutations/defects.json").write_text(json.dumps({"gate": "true", "defects": [
            {"id": "x", "file": "a.txt", "find": "1", "replace": "2", "why": "x"}]}))
        (d / "a.txt").write_text("1\n")
        p = subprocess.run([sys.executable, "harness/mutations/run.py"], cwd=d, capture_output=True, text=True)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("MUTATIONS_REFUSED", p.stdout)

    def test_worktrees_of_the_manager_are_ignored_so_they_do_not_dirty_the_tree(self):
        self.assertIn(".claude/worktrees/", (TPL / ".gitignore").read_text().splitlines())


class ProtectedPaths(unittest.TestCase):
    EXAMPLE = json.loads((TPL / ".agents/protected-paths.example.json").read_text())
    EXAM = ("harness/floor.json", "harness/mutations/defects.json", "qa/scenarios.json")

    def edit(self, root, rel):
        p = subprocess.run([sys.executable, str(TPL / ".agents/hooks/pre_tool_use_protected.py")], capture_output=True, text=True,
                           input=json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(root / rel)}, "cwd": str(root)}))
        return p.returncode

    def project(self, paths):
        d = Path(tempfile.mkdtemp()); (d / ".agents").mkdir()
        (d / ".agents/protected-paths.json").write_text(json.dumps({"paths": paths}))
        return d

    def test_stage_1_leaves_open_what_phase_6_and_the_tasks_must_write(self):
        d = self.project(self.EXAMPLE["paths"])
        for rel in self.EXAM:
            self.assertEqual(self.edit(d, rel), 0, "%s must be writable until the backlog is approved" % rel)
        for rel in ("MISSION.md", "AGENTS.md", ".github/workflows/gate.yml", ".claude/settings.json", ".agents/protected-paths.json"):
            self.assertEqual(self.edit(d, rel), 2, rel)

    def test_stage_2_protects_the_exam_and_the_ratchet(self):
        self.assertCountEqual(self.EXAMPLE["after_phase_6"], self.EXAM)
        d = self.project(self.EXAMPLE["paths"] + self.EXAMPLE["after_phase_6"])
        for rel in self.EXAM:
            self.assertEqual(self.edit(d, rel), 2, rel)

    def test_kickoff_says_when_each_stage_is_switched_on(self):
        self.assertIn("after_phase_6", KICKOFF)
        self.assertIn("stage 1", phase_5())
        self.assertIn("Phase 6: protection, stage 2", KICKOFF)


class Js_ts_files(unittest.TestCase):
    FILES = json.loads((TPL / "harness/stacks.json").read_text())["presets"]["js-ts"]["files"]

    def test_linter_and_formatter_skip_the_base_files(self):
        ox = json.loads(self.FILES[".oxlintrc.json"])["ignorePatterns"]
        pr = self.FILES[".prettierignore"].splitlines()
        for base_dir in (".claude", ".agents", "harness"):
            self.assertTrue(any(p.startswith(base_dir) for p in ox), "oxlint would lint %s" % base_dir)
            self.assertTrue(any(p.startswith(base_dir) for p in pr), "prettier would check %s" % base_dir)
        for p in (*ox, *pr):
            self.assertNotIn(p, ("src/**", "src/", "tests/", "tests/**"), "ignoring the product code defeats the gate")

    def test_vitest_runs_only_src_and_tests(self):
        cfg = self.FILES["vitest.config.ts"]
        include = json.loads(re.search(r"include:\s*(\[.*?\])", cfg).group(1))
        self.assertEqual(include, ["src/**/*.test.ts", "tests/**/*.test.ts"])

    def test_gitignore_knows_node_projects(self):
        lines = (TPL / ".gitignore").read_text().splitlines()
        self.assertIn("node_modules/", lines); self.assertIn("dist/", lines)

    def test_gitignore_keeps_bb_chat_exports_out_of_git(self):
        lines = (TPL / ".gitignore").read_text().splitlines()
        self.assertIn(".bb/", lines); self.assertIn(".DS_Store", lines)

    def test_skill_cache_inside_the_base_does_not_make_it_dirty(self):
        # apply.py keeps fetched skills in <base>/cache; update() skips when `git status` is not empty.
        import subprocess
        root = TPL.parent
        for path in ("cache/skills/x/SKILL.md", "plugins/tokeneconomizer/x", "plugins/egm/x"):
            r = subprocess.run(["git", "-C", str(root), "check-ignore", "-q", path])
            self.assertEqual(r.returncode, 0, "%s must be ignored, otherwise new-project never updates the base" % path)

    def test_kickoff_tells_the_agent_to_write_the_files_before_the_first_gate_run(self):
        s = phase_5()
        self.assertIn("`files`", s)
        self.assertLess(s.index("`files`"), s.index("harness/ci.py --quick"))


class QaScenarioNames(unittest.TestCase):
    def test_documented_names_pass_the_validator_of_qa_run(self):
        pattern = re.search(r're\.fullmatch\(r"([^"]+)", name\)', (TPL / ".agents/skills/qa/scripts/qa_run.py").read_text()).group(1)
        for rel in (".agents/skills/qa/SKILL.md", ".agents/skills/qa/SKILL.md"):
            text = (TPL / rel).read_text(encoding="utf-8")
            names = re.findall(r"`([Tt]-\d+-[A-Za-z-]+)`", text)
            self.assertTrue(names, "%s gives no example name" % rel)
            for name in names:
                self.assertRegex(name, "^(?:%s)$" % pattern, "%s: qa_run.py rejects this scenario name" % rel)


class NotesKickoffTable(unittest.TestCase):
    def test_notes_carries_the_table_the_kickoff_skill_reads_with_a_row_per_phase(self):
        notes = (TPL / "NOTES.md").read_text(encoding="utf-8")
        self.assertIn("\n## Kickoff\n", notes)
        rows = [[c.strip() for c in l.strip("|").split("|")] for l in notes.split("## Kickoff", 1)[1].splitlines() if l.startswith("|")]
        self.assertEqual(rows[0], ["Фаза", "Статус", "Артефакт", "Решение человека"])
        phases = re.findall(r"^\| (\d+b?) \|", KICKOFF, re.M)
        self.assertEqual([r[0].split()[0] for r in rows[2:]], phases)
        self.assertEqual({r[1] for r in rows[2:]}, {"todo"})
        example = KICKOFF.split("## Kickoff", 1)[1]
        self.assertIn("| Фаза | Статус | Артефакт | Решение человека |", example)


class OtherTrialFindings(unittest.TestCase):
    def test_qa_warns_before_the_first_run_that_uv_fetches_third_party_code(self):
        script = (TPL / ".agents/skills/qa/scripts/qa_run.py").read_text()
        repo = re.search(r"git\+(https://github\.com/[\w-]+/[\w-]+)@", script)
        self.assertTrue(repo, "qa_run.py no longer fetches code from git: drop the warning too")
        run = (TPL / ".agents/skills/qa/SKILL.md").read_text().split("## Запуск", 1)[1].split("## Вердикт", 1)[0]
        warning = next(l for l in run.splitlines() if "по сети" in l)
        self.assertIn(repo.group(1).split("github.com/")[1].split("/")[1], warning)
        self.assertLess(run.index(warning), run.index("qa_run.py --check"))
        steps = re.findall(r"^(\d+)\. ", run, re.M)
        self.assertEqual(steps, [str(i) for i in range(1, len(steps) + 1)], "numbered steps must be consecutive")

    def test_total_review_overrides_the_vendored_skill_where_it_breaks(self):
        cmd = (TPL / ".agents/skills/total-review/SKILL.md").read_text()
        self.assertIn("главнее текста навыка", cmd)
        self.assertIn("AGENTS.md", cmd)  # the Codex form and the diff base live there
        self.assertNotRegex(cmd, r'codex exec[^\n]*"<[^>]*>" -')

    def test_manager_brief_covers_the_environment_of_a_fresh_copy_and_syncing_the_branch(self):
        skill = (TPL / ".agents/skills/manager/SKILL.md").read_text()
        protocol = skill.split("# Protocol", 1)[1].split("```", 1)[0]
        for needle in ("node_modules", ".env", "--ignore-scripts", "absolute path"):
            self.assertIn(needle, protocol)
        done = next(l for l in skill.splitlines() if l.startswith("- **done (ship)**"))
        self.assertLess(done.index("rebase main"), done.index("python3 harness/ci.py"))
        self.assertIn("never `merge`", done)


class SpecAndSlices(unittest.TestCase):
    """Three texts used to disagree on when SPEC.md first fills (brief: 'after the first merged task',
    kickoff: 'when behaviour changes'); module-sliced tasks never change behaviour, so it stayed empty."""

    def test_spec_header_kickoff_and_manager_brief_agree_that_only_visible_changes_fill_the_spec(self):
        spec = (TPL / "docs/SPEC.md").read_text(encoding="utf-8").split("-->", 1)[0]
        self.assertIn("первой задачей, которая меняет то, что видит", spec)
        self.assertIn("внутренний модуль", spec)
        self.assertIn("groundwork tasks leave it empty", KICKOFF)
        brief = (TPL / ".agents/skills/manager/SKILL.md").read_text(encoding="utf-8")
        line = next(l for l in brief.splitlines() if l.startswith("<the task's WHEN/THEN criteria"))
        self.assertIn("only when the task changes what the user sees or gets", line)
        self.assertNotRegex(KICKOFF + brief, r"first merged task|первой влитой")

    def test_phase_6_asks_for_vertical_slices_and_marks_groundwork_in_the_outcome(self):
        section = KICKOFF.split("## Phase 6: slice vertically", 1)[1].split("\n## ", 1)[0]
        for needle in ("vertical slices", "every layer", "groundwork", "outcome", "--after"):
            self.assertIn(needle, section)
        row = next(l for l in KICKOFF.splitlines() if l.startswith("| 6 | Backlog"))
        self.assertIn("vertical slices", row)


class ManagerAndPlan(unittest.TestCase):
    def test_plan_header_manager_and_kickoff_agree_the_brief_replaces_the_plan_section(self):
        plan = (TPL / "docs/PLAN.md").read_text(encoding="utf-8").split("-->", 1)[0]
        self.assertIn(".crew/<id>/brief.md", plan)
        self.assertIn("заменяет бриф менеджера", plan)
        self.assertIn("(если он был)", plan)
        manager = (TPL / ".agents/skills/manager/SKILL.md").read_text(encoding="utf-8")
        self.assertIn("takes the place of the task's plan section", manager)
        row = next(l for l in KICKOFF.splitlines() if l.startswith("| 7 | Build loop"))
        self.assertIn("brief replaces the plan section", row)


class CodexInvocation(unittest.TestCase):
    """codex-cli 0.162.1 rejects a trailing `-`. The vendored skills still say it and may not be edited (audit),
    so the project rule lives in AGENTS.md, /total-review and /codex and outranks them."""
    WORKING = 'git diff <база>...HEAD | codex exec --sandbox read-only "<нейтральный промпт>"'
    OWNER = "AGENTS.md"
    POINTERS = (".agents/skills/total-review/SKILL.md", ".agents/skills/codex/SKILL.md")

    def test_the_owner_has_the_working_form_and_the_precedence(self):
        text = (TPL / self.OWNER).read_text(encoding="utf-8")
        self.assertIn(self.WORKING + "`", text)
        self.assertIn("без завершающего `-`", text)
        self.assertRegex(text, r"главнее[^.\n]*(навыка|навыков|таблицы|обёрток)")
        self.assertNotRegex(text, r'codex exec[^\n]*"<[^>]*>" -(?!\w)', "a trailing - is back")
        self.assertRegex(text, r"origin/main"); self.assertRegex(text, r"без remote|нет remote")

    def test_the_wrappers_point_to_the_owner_and_never_carry_the_broken_form(self):
        for rel in self.POINTERS:
            text = (TPL / rel).read_text(encoding="utf-8")
            self.assertIn("AGENTS.md", text, rel)
            self.assertRegex(text, r"главнее", rel)
            self.assertNotRegex(text, r'codex exec[^\n]*"<[^>]*>" -(?!\w)', rel + ": a trailing - is back")

    def test_vendored_skills_keep_the_old_form_untouched(self):
        for rel in (".agents/skills/code-reviewer/SKILL.md", ".agents/skills/codex-plugin-cc/SKILL.md"):
            self.assertRegex((TPL / rel).read_text(encoding="utf-8"), r'codex exec --sandbox read-only "<нейтральный промпт>" -', rel)
        # tests/test_gates.py compares every vendored skill with the hash in the audit ledger


class RatchetStep(unittest.TestCase):
    """The floor stayed at 2 while the gate observed 58, and no mutation covered the new logic: both files are
    protected, so the agent can only say so. /ship and kickoff phase 7 must make it say so."""

    def test_ship_and_kickoff_phase_7_tell_the_agent_to_compare_and_report_not_edit(self):
        ship = (TPL / ".agents/skills/ship/SKILL.md").read_text(encoding="utf-8")
        row = next(l for l in KICKOFF.splitlines() if l.startswith("| 7 | Build loop"))
        for needle in ("UNIT_PASSED tests=N", "unit_tests", "harness/floor.json", "человеческим коммитом", "defects.json"):
            self.assertIn(needle, ship, "/ship")
        # kickoff does not restate the rule: /ship step 2а owns it and phase 7 points there
        for needle in ("/ship", "2а", "floor"):
            self.assertIn(needle, row, "kickoff phase 7")
        self.assertLess(ship.index("UNIT_PASSED tests=N"), ship.index("Ревью: `piv-triage-pr`"))
        self.assertIn("сам их не правь", ship)
        self.assertIn("never edits", row)

    def test_the_field_the_step_names_exists_in_the_floor_file_and_is_what_ci_reads(self):
        self.assertIn("unit_tests", json.loads((TPL / "harness/floor.json").read_text()))
        self.assertIn("unit_tests", (TPL / "harness/ci.py").read_text())


class GitInTheCopy(unittest.TestCase):
    """Workers reported 'the isolation hook blocks git commands that rtk rewrites'. No hook of the base is named
    that and none refuses git on its own, so the cause is not in the base's code (undetermined). What the code
    does show: the judge's offline allow-list did not know the `rtk git ...` spelling."""

    def judge(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("judge", TPL / ".agents/hooks/pre_tool_use_judge.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        return mod

    def test_rtk_spelling_of_a_safe_command_is_as_safe_as_the_plain_one(self):
        safe = self.judge().is_trivially_safe
        for cmd in ("git status", "rtk git status", "rtk git log -5", "rtk ls -la"):
            self.assertTrue(safe("Bash", {"command": cmd}), cmd)
        for cmd in ("git push", "rtk git push", "rtk git checkout -b x", "rtk rm x", "rtk", "rtk curl http://x"):
            self.assertFalse(safe("Bash", {"command": cmd}), cmd)

    def test_manager_brief_asks_for_the_verbatim_error_instead_of_a_workaround(self):
        protocol = (TPL / ".agents/skills/manager/SKILL.md").read_text(encoding="utf-8").split("# Protocol", 1)[1]
        line = next(l for l in protocol.splitlines() if l.startswith("- A `git` command refused"))
        for needle in ("word for word", "report.md", ".crew/<id>/", "blocked", "/usr/bin/git"):
            self.assertIn(needle, line)

    def test_no_hook_of_the_base_refuses_git_by_itself(self):
        hooks = TPL / ".agents/hooks"
        for hook in hooks.glob("pre_tool_use_*.py"):
            for payload in ("git checkout -b feat/x", "git status", "git add -A", "git commit -m x"):
                p = subprocess.run([sys.executable, str(hook)], capture_output=True, text=True, cwd=tempfile.mkdtemp(),
                                   input=json.dumps({"tool_name": "Bash", "tool_input": {"command": payload}}))
                self.assertEqual(p.returncode, 0, "%s refuses `%s`: %s" % (hook.name, payload, p.stderr))


if __name__ == "__main__":
    unittest.main()
