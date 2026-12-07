---
name: bombadil
description: "Фаззинг интерфейса Bombadil (Antithesis): случайные действия в браузере и проверка свойств после каждого шага, без LLM и ключей. Используй в фазе /qa после сценариев, когда человек просит поискать то, о чём сценарии не подумали, или перед релизом веб-интерфейса."
---
# Фаззинг интерфейса: Bombadil

Bombadil (github.com/antithesishq/bombadil, MIT) сам ходит по веб-приложению случайными действиями и после каждого шага проверяет свойства. Встроенные свойства ловят необработанные исключения, отклонённые промисы, ошибки в консоли и ответы HTTP 4xx/5xx без единой строки спецификации. Он дополняет `/qa` (сценарии WHEN/THEN) и не заменяет его. Версия ниже 1.0: `shrink` и часть функций экспериментальные.

## Установка (один раз, с «да» человека)
Пакет npm несёт готовые бинарники (macOS на Apple Silicon, Linux x64 и arm64; Intel Mac не поддерживается), скрипты установки не нужны:

```bash
npm install --save-dev --save-exact --ignore-scripts @antithesishq/bombadil@0.8.0
```

Нужен Chrome или Chromium. Новая зависимость: запись TD в `docs/DECISIONS.md`.

## Прогон
Только локальное приложение (`localhost`), запущенное заранее. Без аккаунтов, платежей и отправки сообщений: Bombadil нажимает всё подряд.

```bash
npx --no-install bombadil browser test --headless --time-limit 2m --exit-on-violation --output-path logs/bombadil-trace --output-path-overwrite http://localhost:3000
```

Свои свойства пишутся на TypeScript (`always`, `eventually`, `next`) в `qa/bombadil.spec.ts` и передаются последним аргументом; справка: `npx --no-install bombadil browser test --help`. Повтор найденного (без `--time-limit` и `--exit-on-violation`): `npx --no-install bombadil browser test --reproduce logs/bombadil-trace http://localhost:3000`; просмотр трассы со скриншотами: `npx --no-install bombadil browser inspect logs/bombadil-trace`.

## Отчёт
`FUZZ_OK time=<лимит>` или `FUZZ_FAILED <свойство>: <первая ошибка>` и путь к трассе. Нарушение это дефект продукта: называю его и как повторить, сам не чиню без моего ответа. Лимит времени не поднимаю ради зелёного результата.
