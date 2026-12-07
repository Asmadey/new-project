#!/usr/bin/env python3
"""Print every command and skill of this project with a one-line explanation (command /menu).

Quick commands are listed in .agents/commands/<name>.md, each a link to .agents/skills/<name>/SKILL.md:
agents (Claude Code, Codex, pi, bb) load skills, none reads a commands folder, and Codex skips a SKILL.md
that is itself a link, so the text has to sit in the skill. COMMANDS names
the commands in menu order; the rest of .agents/skills is listed as skills. A skill
without a Russian one-liner below is shown with the start of its own description.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # .agents/
COMMANDS = ["next", "gate", "qa", "deepsec", "ship", "deploy", "where", "crew", "firstmate", "total-review", "codex", "prior-art", "stack-check", "cases", "audit-skill", "goalbuddy", "blast", "ui", "magic", "rn", "taste", "menu"]
QA_RU = "Проверить приложение в браузере по сценариям (jev-ultrafast) и вынести вердикт"
SKILLS_RU = {
    "kickoff": "идея из VISION.md → PRD → миссия → prior art → архитектура → каркас → бэклог → первая задача",
    "manager": "режим менеджера: вы говорите только с ним, он раздаёт задачи работникам, проверяет их и отчитывается (доска: /crew)",
    "session-band": "полоса над полем ввода: таймер кэша, контекст, лимиты 5ч/неделя, стоимость сессии, улучшение промпта, передача сессии",
    "assumptions": "панель допущений: агент записывает, что решил без вас; вы отмечаете верно или неверно и отправляете поправки",
    "unlazy": "долгая задача «до конца»: критерии приёмки в GATES.md до начала, перепроверка перед отчётом",
    "goal-prep": "доска цели GoalBuddy в docs/goals/<slug>/: intake, задачи Scout/Judge/Worker; исполнение /goalbuddy",
    "no-mistakes": "гейт перед PR: ревью, тесты, линт, push и PR через локальный прокси (нужен бинарник no-mistakes)",
    "refine": "уточнить правила после повторившегося сбоя: до трёх правок с доказательством, по вашему одобрению, откат через git revert",
    "stow": "сохранить знания сессии в заметки перед паузой или сменой сессии",
    "lavish": "план, сравнение или диаграмма как HTML-страница с пометками (запуск: .agents/scripts/lavish)",
    "show-me": "показать тему разговора схемой, деревом вызовов, диффом или одной HTML-страницей вместо текста",
    "easement": "держать код в границах архитектуры из easement.yml: easement check, propose, explain",
    "diagnostic-reasoning": "разбор бага до правки кода: воспроизведение, причина, проверка гипотезы",
    "skillspector": "аудит внешнего навыка перед установкой (то же, что /audit-skill)",
    "neuroarxiv": "проверка идеи по arXiv (то же, что /prior-art)",
    "low-toten": "экономный режим ответа; уровни: /low-toten lite|full|ultra, выключить: «normal mode»",
    "rtk-cli-optimize": "сжатие вывода команд: rtk gain, rtk recall <id>",
    "graft": "граф кода: graft ask, graft callers, graft map",
    "code-reviewer": "ревью двумя моделями (то же, что /total-review)",
    "codex-plugin-cc": "делегирование в Codex CLI (то же, что /codex)",
    "shadcn": "компоненты shadcn/ui (то же, что /ui)",
    "magicui": "анимированные компоненты Magic UI (то же, что /magic)",
    "react-native-skills": "правила React Native / Expo (то же, что /rn)",
    "tastemaker": "дизайн без шаблонности (то же, что /taste)",
    "prime-codebase": "быстро изучить кодовую базу в начале сессии",
    "plan-create-prd": "PRD из идеи: проблема, гипотеза, MVP, метрики",
    "plan-architecture": "выбор подхода и стека с вариантами и рисками",
    "piv-plan-implementation": "план реализации одной задачи",
    "piv-implement": "реализация по плану, проверка на каждом шаге",
    "piv-validate": "полный прогон проверок проекта",
    "piv-review-changes": "ревью незакоммиченных изменений",
    "piv-triage-pr": "какая глубина ревью нужна этому диффу",
    "piv-review-pr": "полное ревью открытого PR",
    "piv-fix-review-findings": "разобрать и исправить находки ревью",
    "piv-investigate-issue": "найти корневую причину по issue",
    "piv-commit": "атомарный коммит с осмысленным сообщением",
    "piv-create-pr": "push ветки и открытие PR",
    "worktree-create": "отдельные рабочие копии для параллельной работы",
    "hooks-create": "новый хук по описанию",
    "skills-create": "новый навык или разбор слишком толстого",
    "rules-create-global": "собрать правила проекта из PRD или кода",
    "rules-check-drift": "сверить правила с кодом после изменений",
}
BUILTIN = [
    ("/help", "справка Claude Code", "/menu"),
    ("/status", "версия, аккаунт и подключение Claude Code", "/where"),
    ("/review", "встроенное ревью PR", "/total-review"),
]


def frontmatter(path):
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    head = text[3:end] if end > 0 else ""
    meta, key = {}, None
    for line in head.splitlines():
        match = re.match(r"^([A-Za-z-]+):[ \t]*(.*)$", line)
        if match:
            key, value = match.group(1), match.group(2).strip()
            meta[key] = "" if value in (">", ">-", "|", "|-") else value.strip("\"'")
        elif key and line.startswith((" ", "\t")):
            meta[key] = (meta[key] + " " + line.strip()).strip()
    return meta


def short(text, limit=96):
    text = " ".join(text.split())
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"


def main():
    skills = {p.parent.name: frontmatter(p) for p in sorted((ROOT / "skills").glob("*/SKILL.md"))}
    width = max([len(n) for n in skills] + [8]) + 2
    out = ["КОМАНДЫ ПРОЕКТА", f"  {'/kickoff':<{width}} {SKILLS_RU['kickoff']}"]
    for name in COMMANDS:
        if name in skills:
            about = QA_RU if name == "qa" else re.sub(r"\.? Использовать, когда человек пишет /[\w-]+\.$", "", skills[name].get("description", ""))
            out.append(f"  {'/' + name:<{width}} {about.split('. Использовать, когда')[0]}")
    out += ["", "НАВЫКИ (вызываются по имени, например /manager; агент подключает их и сам, когда задача подходит)"]
    for name, meta in skills.items():
        if name == "kickoff" or name in COMMANDS:
            continue
        out.append(f"  {'/' + name:<{width}} {SKILLS_RU.get(name) or short(meta.get('description', ''))}")
    mods = sorted(p.parent.parent for p in (ROOT / "skills").glob("*/.claude-plugin/plugin.json"))
    if mods:
        out += ["", "МОДЫ (интерфейс Claude Code; грузятся сами в доверенной папке проекта, одноимённый глобальный мод главнее)"]
        for mod in mods:
            try:
                about = json.loads((mod / ".claude-plugin/plugin.json").read_text(encoding="utf-8")).get("description", "")
            except Exception:
                about = ""
            out.append(f"  {mod.name:<{width}} {SKILLS_RU.get(mod.name) or short(about, 120)}")
    out += ["", "ИМЕНА, ЗАНЯТЫЕ CLAUDE CODE (поэтому команды проекта называются иначе)"]
    out += [f"  {builtin:<10} {what}; в проекте: {ours}" for builtin, what, ours in BUILTIN]
    out += ["", "СТОП-КНОПКА: `touch .agent-stop` в терминале останавливает агента, `rm .agent-stop` отпускает."]
    sys.stdout.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
