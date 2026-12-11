// Визард установки new.project: шаги и варианты приходят из wizard/catalog.json через /api/state.
"use strict";
const TOKEN = new URLSearchParams(location.search).get("t") || "";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const BUDGET = 15000;

let S = null;            // состояние с сервера
let cur = 0;             // индекс текущего шага
const chosen = new Set(); // выбранные модули
const installed = new Set();
const answers = { vision: {} };
let phase = "edit";      // edit | installing | done
let planSeq = 0;         // the newest /api/plan request; older answers are dropped
// A module of a project installed by profile can be unticked (removal); in a project installed whole, without a
// profile, there is no record of what the base put there, so nothing is removed.
const locked = (m) => S.legacy && installed.has(m);

async function api(path, body) {
  const r = await fetch(path, {
    method: body ? "POST" : "GET",
    headers: { "X-Wizard-Token": TOKEN, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || "ошибка " + r.status);
  return data;
}

function visible(step) {
  return !step.when || (step.when === "ui" && answers.ui === "yes");
}

function stepModules(step) {
  return step.modules || (step.groups || []).flatMap((g) => g.modules);
}

function init(state) {
  S = state;
  const prev = state.installed;
  for (const step of S.steps) {
    if (step.kind === "answer") {
      const def = step.options.find((o) => o.default && !o.later) || step.options.find((o) => !o.later);
      answers[step.answer] = prev?.answers?.[step.answer] || def?.id;
    }
  }
  answers.vision_mode = prev ? "no" : "yes";
  if (prev) {
    prev.modules.forEach((m) => { chosen.add(m); installed.add(m); });
  } else if (S.legacy) {
    Object.keys(S.modules).forEach((m) => { chosen.add(m); installed.add(m); });
  } else {
    for (const [id, m] of Object.entries(S.modules)) if (m.default) chosen.add(id);
    applyStackDefaults();
  }
  render();
}

// A chosen answer option brings its modules (stack React -> shadcn, Harness Pi -> pi) and drops those of the others.
function applyAnswerModules(step) {
  for (const o of step.options) (o.modules || []).forEach((m) => { if (!locked(m)) chosen.delete(m); });
  const opt = step.options.find((o) => o.id === answers[step.answer]);
  (opt?.modules || []).forEach((m) => chosen.add(m));
}

function applyStackDefaults() {
  S.steps.filter((s) => s.kind === "answer").forEach(applyAnswerModules);
}

function selectedModules() {
  // модуль шага, скрытого ответом (например UI без интерфейса), не ставится, если он ещё не стоит
  const hidden = new Set(S.steps.filter((s) => !visible(s)).flatMap(stepModules));
  return [...chosen].filter((m) => installed.has(m) || (!hidden.has(m) && fitsHarness(m))).sort();
}

function budget() {
  return S.core_weight + selectedModules().reduce((a, m) => a + (S.modules[m].weight || 0), 0);
}

function renderSide() {
  const side = $("side");
  let html = `<div class="brand">new.project <small>${esc(S.project)}</small></div>`;
  S.steps.forEach((s, k) => {
    const skip = !visible(s);
    const cls = ["nav", k === cur ? "cur" : "", k < cur && !skip ? "done" : "", skip ? "skip" : ""].join(" ");
    html += `<button class="${cls}" data-k="${k}" type="button" ${skip || phase !== "edit" ? "disabled" : ""}>
      <span class="dot">${k < cur && !skip ? "✓" : k + 1}</span><span class="lbl">${esc(s.title)}</span></button>`;
  });
  const t = budget(), pct = Math.min(100, Math.round((t / BUDGET) * 100));
  html += `<div class="budget">Описания навыков в контексте<div class="bar ${pct > 75 ? "hot" : ""}"><i style="width:${pct}%"></i></div>
    <div style="margin-top:4px">≈ ${t.toLocaleString("ru")} из ${BUDGET.toLocaleString("ru")} токенов</div></div>`;
  side.innerHTML = html;
  side.querySelectorAll(".nav[data-k]").forEach((b) => b.addEventListener("click", () => { cur = +b.dataset.k; render(); }));
  const c = side.querySelector(".nav.cur");
  if (c && side.scrollWidth > side.clientWidth) side.scrollLeft = c.offsetLeft - side.clientWidth / 2 + c.offsetWidth / 2;
}

function needsLine(m) {
  const parts = [...(m.tools || []).map((t) => (S.tools[t] ? t : t + " (нет)")), ...(m.keys || []).map((k) => "ключ " + k + (S.keys[k] ? "" : " (нет)"))];
  return parts.length ? `<div class="ds" style="font-size:11.5px;color:var(--f40)">нужно: ${esc(parts.join(", "))}</div>` : "";
}

function optCard({ kind, on, title, desc, tags = [], extra = "", data = "", cls = "" }) {
  return `<div class="opt ${on ? "on" : ""} ${cls}" ${data}>
    <span class="mark ${kind === "radio" ? "r" : "c"}"></span>
    <div><div class="nm">${esc(title)}${tags.join("")}</div>${desc ? `<div class="ds">${esc(desc)}</div>` : ""}${extra}</div></div>`;
}

const tag = (t, c = "") => `<span class="tg ${c}">${esc(t)}</span>`;

// A module bound to some harnesses (firstmate: Claude Code, Pi) is shown only for them.
// A module bound to answers ("when": {"stack": ["rn"]}) is shown only when they match.
const fitsHarness = (id) => (!S.modules[id].harness || S.modules[id].harness.includes(answers.harness))
  && Object.entries(S.modules[id].when || {}).every(([key, values]) => values.includes(answers[key]));

function moduleCard(id, kind) {
  const m = S.modules[id];
  if (!fitsHarness(id) && !installed.has(id)) return "";
  const isInst = installed.has(id);
  const tags = [];
  if (m.default && !S.installed) tags.push(tag("рекомендуем", "rec"));
  if (m.tokens) tags.push(tag("+токены", "tok"));
  if (m.experimental) tags.push(tag("эксп.", "exp"));
  if (isInst) tags.push(tag("установлен"));
  const note = m.note ? `<div class="warn">${esc(m.note)}</div>` : "";
  return optCard({ kind, on: chosen.has(id), title: m.title, desc: m.desc, tags, extra: needsLine(m) + note,
    data: `data-mod="${esc(id)}"`, cls: isInst ? "inst" : "" });
}

// A group of modules: checkboxes, or one choice ("kind": "radio", optional "none" card) such as the design generator.
function groupBlock(g, gi) {
  const radio = g.kind === "radio";
  const visible = g.modules.filter((m) => fitsHarness(m) || installed.has(m));
  if (!visible.length) return "";
  const none = radio && g.none ? optCard({ kind: "radio", on: !visible.some((m) => chosen.has(m)), title: g.none,
    data: `data-gnone="${gi}"` }) : "";
  return `<div class="grp"><div class="gl">${esc(g.label)}</div><div class="opts">${none}`
    + visible.map((m) => moduleCard(m, radio ? "radio" : "check").replace('class="opt', `data-group="${gi}" class="opt`)).join("")
    + `</div></div>`;
}

function stepBody(step) {
  let html = "";
  if (step.kind === "answer") {
    html += `<div class="opts">` + step.options.map((o) => optCard({
      kind: "radio", on: answers[step.answer] === o.id, title: o.title, desc: o.desc,
      tags: [...(o.tags || []).map((t) => tag(t)), o.later ? tag("появится позже") : ""],
      data: o.later ? "" : `data-ans="${esc(step.answer)}" data-val="${esc(o.id)}"`, cls: o.later ? "later" : "",
    })).join("") + `</div>`;
    html += (step.groups || []).map(groupBlock).join("");
  } else if (step.kind === "radio") {
    const none = stepModules(step).every((m) => !chosen.has(m));
    html += `<div class="opts">` + optCard({ kind: "radio", on: none, title: step.none, desc: step.none_desc,
      data: `data-none="${step.id}"`, cls: stepModules(step).some(locked) ? "later" : "" });
    html += stepModules(step).map((m) => moduleCard(m, "radio")).join("");
    html += (step.later || []).map((l) => optCard({ kind: "radio", on: false, title: l.title, desc: l.desc, tags: [tag("появится позже")], cls: "later" })).join("");
    html += `</div>`;
  } else if (step.kind === "check" && step.groups) {
    html += step.groups.map(groupBlock).join("");
  } else if (step.kind === "check") {
    html += `<div class="opts">` + stepModules(step).map((m) => moduleCard(m, "check")).join("") + `</div>`;
  } else if (step.kind === "vision") {
    html += `<div class="opts">` + [["yes", "Да, ответить на вопросы", "Ответы лягут в VISION.md."], ["no", "Позже", "VISION.md останется заготовкой для /kickoff."]]
      .map(([v, t, d]) => optCard({ kind: "radio", on: answers.vision_mode === v, title: t, desc: d, data: `data-vision="${v}"` })).join("") + `</div>`;
    if (answers.vision_mode === "yes") {
      html += `<div class="grp"><div class="gl">Вопросы</div>` + step.questions.map((q) => `<div class="vq"><label for="vq-${q.id}">${esc(q.label)}</label>
        <textarea id="vq-${q.id}" data-q="${q.id}" rows="2" maxlength="4000">${esc(answers.vision[q.id] || "")}</textarea></div>`).join("") + `</div>`;
    }
  } else if (step.kind === "summary") {
    html += summary();
  }
  return html;
}

function summary() {
  const mods = selectedModules();
  const rows = S.steps.filter((s) => visible(s) && s.kind !== "summary").map((s) => {
    let val = "";
    if (s.kind === "answer") val = s.options.find((o) => o.id === answers[s.answer])?.title || "";
    else if (s.kind === "vision") val = answers.vision_mode === "yes" && Object.values(answers.vision).some((v) => v.trim()) ? "ответы в VISION.md" : "позже";
    else {
      const ms = stepModules(s).filter((m) => mods.includes(m)).map((m) => S.modules[m].title);
      val = ms.length ? ms.join(", ") : s.kind === "radio" ? s.none : "ничего";
    }
    return `<li><span>${esc(s.title)}</span><span>${esc(val)}</span></li>`;
  }).join("");
  const tools = new Set(["git", "python3", "uv"]), keys = new Set();
  mods.forEach((m) => { (S.modules[m].tools || []).forEach((t) => tools.add(t)); (S.modules[m].keys || []).forEach((k) => keys.add(k)); });
  const toolRows = [...tools].map((t) => `<li><span>${esc(t)}</span>${S.tools[t] ? `<span class="ok">есть</span>` : `<span class="miss">нет: new-project --tools</span>`}</li>`).join("");
  const keyRows = [...keys].map((k) => `<li><span>${esc(k)}</span>${S.keys[k] ? `<span class="ok">задан</span>` : `<span class="miss">нет в .env</span>`}</li>`).join("") || "<li>не нужны</li>";
  return `<div class="sum">
    <div class="box wide"><h3>В проект</h3><div class="ds" style="margin:-2px 0 8px;color:var(--f40);font-size:12px;word-break:break-all">${esc(S.path)}</div><ul class="rows">${rows}</ul></div>
    <div class="box"><h3>На машине</h3><ul>${toolRows}</ul></div>
    <div class="box"><h3>Ключи в .env</h3><ul>${keyRows}</ul></div>
    <div class="box wide" id="plan" hidden></div>
  </div><div class="log" id="log">${phase === "edit" ? "Нажми «Установить», и здесь пойдёт лог установки." : ""}</div><div id="result"></div>`;
}

function render() {
  if (!visible(S.steps[cur])) cur = Math.min(cur + 1, S.steps.length - 1);
  const step = S.steps[cur];
  renderSide();
  const head = `<div class="eyebrow">Шаг ${cur + 1} из ${S.steps.length}</div><h1>${esc(step.q)}</h1><div class="sub">${esc(step.sub || "")}</div>`;
  const note = S.installed && cur === 0 ? `<div class="notice">Проект уже поставлен по профилю: установленные модули отмечены, новые можно добавить. Снятая галочка удаляет модуль; что именно уйдёт, покажет сводка до установки.</div>`
    : S.legacy && cur === 0 ? `<div class="notice">Проект поставлен целиком, без профиля: все модули уже стоят.</div>` : "";
  $("body").innerHTML = head + note + stepBody(step);
  $("back").disabled = cur === 0 || phase !== "edit";
  $("next").textContent = step.kind === "summary" ? (phase === "done" ? "Готово" : "Установить") : "Далее";
  $("next").disabled = phase === "installing" || (step.kind === "summary" && phase === "done");
  $("hint").textContent = step.kind === "summary" ? "профиль → .agents/profile.json" : "";
  bind();
  if (step.kind === "summary" && phase === "edit") loadPlan();
}

// "Будет удалено": the server computes it from the catalog's ownership and the project's manifest of hashes.
async function loadPlan() {
  const seq = ++planSeq;
  const mods = selectedModules();
  // a retired module (replaced by another one) goes on any choice
  if (!S.installed || (![...installed].some((m) => !mods.includes(m)) && !(S.installed.retired || []).length)) return;
  let p;
  try { p = await api("/api/plan", { modules: mods }); } catch (e) { p = { error: e.message }; }
  const box = $("plan");
  if (seq !== planSeq || !box) return;
  if (p.error) { box.hidden = false; box.innerHTML = `<h3>Будет удалено</h3><div class="notice err">Список не получен: ${esc(p.error)}</div>`; return; }
  if (!p.modules.length) return;
  const li = (t, cls = "") => `<li><span class="${cls}">${esc(t)}</span></li>`;
  const shown = p.paths.slice(0, 12).map((x) => li(x)).join("") + (p.paths.length > 12 ? li(`и ещё ${p.paths.length - 12}`) : "");
  const other = [
    ...p.settings.map((x) => "settings.json: " + x),
    ...p.mcp.map((x) => "MCP-сервер " + x + " в .mcp.json"),
    ...p.gate.map((x) => "ступень ворот " + x),
    ...(p.agents ? [`строк AGENTS.md: ${p.agents}`] : []),
  ].map((x) => li(x)).join("");
  const kept = p.kept.map((k) => li(`${k.path} — ${k.why}`, "warn")).join("");
  const machine = p.machine.map((m) => li(`${m.title}: ${m.hint}`)).join("");
  box.hidden = false;
  box.innerHTML = `<h3>Будет удалено</h3>
    <div class="ds" style="margin:-2px 0 6px">Модули: ${esc(p.modules.map((m) => p.titles[m] || m).join(", "))}. Если проверка после удаления не пройдёт, всё вернётся как было.</div>
    <ul>${shown || li("файлов нет")}${other}</ul>
    ${kept ? `<h3 style="margin-top:10px">Останется: правлено вручную</h3><ul>${kept}</ul>` : ""}
    ${machine ? `<h3 style="margin-top:10px">На машине не удаляется</h3><ul>${machine}</ul>` : ""}`;
}

function bind() {
  document.querySelectorAll(".opt[data-mod]").forEach((el) => el.addEventListener("click", () => {
    const id = el.dataset.mod;
    if (phase !== "edit" || locked(id)) return;
    const step = S.steps[cur];
    const group = el.dataset.group !== undefined ? (step.groups || [])[+el.dataset.group] : null;
    if (step.kind === "radio") { stepModules(step).forEach((m) => chosen.delete(m)); chosen.add(id); }
    else if (group && group.kind === "radio") { group.modules.forEach((m) => { if (!locked(m)) chosen.delete(m); }); chosen.add(id); }
    else if (chosen.has(id)) chosen.delete(id); else chosen.add(id);
    render();
  }));
  document.querySelectorAll(".opt[data-gnone]").forEach((el) => el.addEventListener("click", () => {
    if (phase !== "edit") return;
    (S.steps[cur].groups[+el.dataset.gnone].modules).forEach((m) => { if (!locked(m)) chosen.delete(m); });
    render();
  }));
  document.querySelectorAll(".opt[data-none]").forEach((el) => el.addEventListener("click", () => {
    const step = S.steps[cur];
    if (phase !== "edit" || stepModules(step).some(locked)) return;
    stepModules(step).forEach((m) => chosen.delete(m));
    render();
  }));
  document.querySelectorAll(".opt[data-ans]").forEach((el) => el.addEventListener("click", () => {
    if (phase !== "edit") return;
    answers[el.dataset.ans] = el.dataset.val;
    applyAnswerModules(S.steps.find((s) => s.answer === el.dataset.ans));
    if (el.dataset.ans === "harness") {
      const orch = S.steps.find((s) => s.id === "orchestration");
      const picked = stepModules(orch).filter((m) => chosen.has(m));
      if (picked.length && !picked.some(fitsHarness) && S.modules.manager) chosen.add("manager");
    }
    render();
  }));
  document.querySelectorAll(".opt[data-vision]").forEach((el) => el.addEventListener("click", () => {
    answers.vision_mode = el.dataset.vision;
    render();
  }));
  document.querySelectorAll("textarea[data-q]").forEach((el) => el.addEventListener("input", () => { answers.vision[el.dataset.q] = el.value; }));
}

function go(delta) {
  let k = cur;
  do { k += delta; } while (k > 0 && k < S.steps.length - 1 && !visible(S.steps[k]));
  cur = Math.max(0, Math.min(S.steps.length - 1, k));
  render();
}

async function install() {
  phase = "installing";
  render();
  const payload = { modules: selectedModules(), answers: { ...answers, vision: answers.vision_mode === "yes" ? answers.vision : {} } };
  try {
    await api("/api/apply", payload);
  } catch (e) {
    phase = "edit";
    render();
    $("result").innerHTML = `<div class="notice err">Не запустилось: ${esc(e.message)}</div>`;
    return;
  }
  let from = 0;
  const log = $("log");
  log.textContent = "";
  for (;;) {
    const r = await api("/api/log?from=" + from).catch(() => ({ lines: [], done: false }));
    for (const line of r.lines) {
      const div = document.createElement("div");
      div.textContent = line;
      if (/FAIL|ОШИБКА|MISSING/.test(line)) div.className = "fail";
      else if (/_OK\b|^OK/.test(line)) div.className = "okl";
      log.appendChild(div);
    }
    from += r.lines.length;
    log.scrollTop = log.scrollHeight;
    if (r.done) {
      phase = "done";
      $("next").textContent = "Готово";
      $("next").disabled = true;
      $("back").disabled = true;
      $("result").innerHTML = r.code === 0
        ? `<div class="notice ok">Готово. Вкладку можно закрыть: агент увидит результат и продолжит (/kickoff).</div>`
        : `<div class="notice err">Установка не прошла (код ${r.code}). Созданное откатано; причина в строках выше.</div>`;
      return;
    }
    await new Promise((res) => setTimeout(res, 500));
  }
}

$("back").addEventListener("click", () => go(-1));
$("next").addEventListener("click", () => {
  if (S.steps[cur].kind === "summary") { if (phase === "edit") install(); return; }
  go(1);
});

api("/api/state").then(init).catch((e) => {
  $("body").innerHTML = `<div class="notice err">Визард не загрузился: ${esc(e.message)}. Откройте ссылку из вывода команды целиком, вместе с ?t=…</div>`;
});
