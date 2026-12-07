---
name: e2e-playwright
description: "Детерминированная e2e-регрессия на Playwright с видео, трассой и проверкой доступности axe; ступень e2e ворот. Используй, когда сценарий /qa устоялся и его надо заморозить тестом, когда подключаешь ступень e2e на /kickoff или когда человек просит проверку с видео."
---
# E2E на Playwright: видео, трасса, axe

Сценарий агента (`/qa`, `qa/scenarios.json`) нужен для приёмки нового. Устоявшийся сценарий замораживается здесь обычным тестом: он детерминирован, бесплатен, без LLM и идёт в ступень `e2e` ворот. Упавший тест оставляет видео, трассу и скриншот: это доказательство, которое человек может открыть сам.

## Установка (один раз, с «да» человека)
Версии закреплены; сверь их с `/stack-check` и поменяй здесь, если он нашёл новее. Скрипты установки выключены (`.agents/rules/security-checklist.md`).

```bash
npm install --save-dev --save-exact --ignore-scripts @playwright/test@1.65.1 @axe-core/playwright@4.14.1
npx --no-install playwright install chromium   # браузер с CDN Playwright, около 150 МБ
```

`playwright.config.ts` в корне проекта:

```ts
import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  outputDir: "logs/e2e",
  reporter: [["list"], ["html", { open: "never", outputFolder: "logs/e2e-report" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    video: "retain-on-failure",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
```

Порт и команда запуска приложения берутся из `ARCHITECTURE.md`; если приложение поднимает скрипт, добавь `webServer: { command, url, reuseExistingServer: true }`. `logs/` уже в `.gitignore`: видео и трассы с данными страниц в git не уходят. Если стоит Oxlint или Prettier, добавь `e2e/` в их проверку, а `logs/` в игнор.

## Тест сценария и доступность
Один файл `e2e/<сценарий>.spec.ts` на сценарий WHEN/THEN; имя теста повторяет критерий. Проверка axe идёт в том же тесте, после того как страница дошла до нужного состояния:

```ts
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

test("WHEN гость открывает главную THEN видит кнопку входа", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Войти" })).toBeVisible();
  const a11y = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  expect(a11y.violations).toEqual([]);
});
```

Локаторы по роли и подписи (`getByRole`, `getByLabel`), не по CSS-классам: так тест заодно проверяет, что элемент доступен. Нарушение axe это дефект интерфейса, а не повод выключить правило; исключение правила только с моего согласия и с причиной в комментарии рядом.

## Подключение к воротам
В `harness/harness.config.json`: `"e2e": "npx --no-install playwright test"`. Приложение к прогону ворот должно быть запущено (или поднято `webServer`). Ступень `e2e` красная: открой `npx --no-install playwright show-trace logs/e2e/<тест>/trace.zip` или видео рядом и назови первую причину. Тест под код не подгоняю.

## Отчёт
`E2E_OK tests=N` или `E2E_FAILED <тест>: <первая причина>` и путь к видео и трассе упавшего теста.
