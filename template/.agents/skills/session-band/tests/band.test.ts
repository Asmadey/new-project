import { expect, mock, test } from 'claude-code/testing'

const BAND = {
  plugin: 'session-band',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isWorking: false,
    maxRows: 20,
    bodyColumns: 120,
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const

const TURN = {
  answer: 'Done: the migration is written and tests are green.',
  durationMs: 1_000,
  isAborted: false,
  reason: 'answer',
  usage: {
    model: 'claude-opus-5-5',
    input_tokens: 10,
    output_tokens: 10,
    cache_creation_input_tokens: 0,
    cache_read_input_tokens: 108_000,
  },
} as const

test('the band reads like the screenshot', { options: { suggestNext: false } }, async ($, on) => {
  const clock = mock.clock(on, { now: 1_000_000 })
  // Another mod's note beneath this one, which the band has to keep.
  on('ui.render', { component: 'AbovePrompt' }, ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    return Box({ key: 'theirs', children: [Text({ children: ['note from another mod'] })] })
  })
  on('session.measure', ($, e) => ({ changed: e.changed }))
  on('turn.complete', ($, e) => ({ text: e.answer, usage: e.usage }))

  await $.session.measure({
    context: { tokens: 108_000, window: 1_000_000, percent: 11 },
    rateLimits: [
      { kind: 'five_hour', percentUsed: 9 },
      { kind: 'seven_day', percentUsed: 59 },
    ],
    cost: { usd: 0.92 },
    changed: ['context', 'rateLimits', 'cost'],
  })
  await $.turn.complete({ ...TURN, turnId: 't1' })
  await clock.advance(4 * 60_000)

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect((await ui.find({ key: 'cache' }))?.text).toBe('● cache 55:00')
    expect((await ui.find({ key: 'ctx' }))?.text).toBe('ctx 108k')
    // 108k tokens at Opus 5.5's $4/MTok, written to the 1-hour cache at 2x.
    expect((await ui.find({ key: 'rewrite' }))?.text).toBe('rewrite ≈ $0.86')
    expect((await ui.find({ key: 'limits' }))?.text).toBe('5h 9% · week 59%')
    expect((await ui.find({ key: 'cost' }))?.text).toBe('session $0.92')
    expect((await ui.find({ key: 'theirs' }))?.text).toBe('note from another mod')
    await ui.unmount()
  }

  await clock.advance(55 * 60_000 - 1_000)
  let ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ key: 'cache' }))?.text).toBe('● cache 00:01')
  await ui.unmount()

  await clock.advance(1_000)
  ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ key: 'cache' }))?.text).toBe('○ cache 00:00')
  expect((await ui.find({ type: 'Text', text: '○ cache 00:00' }))?.props.color).toBe('error')
  await ui.unmount()
})

test('next steps come from the small model and go out as a prompt', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000_000 })
  // Another mod's note beneath this one, which the band has to keep.
  on('ui.render', { component: 'AbovePrompt' }, ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    return Box({ key: 'theirs', children: [Text({ children: ['note from another mod'] })] })
  })
  const sent: string[] = []
  on('turn.complete', ($, e) => ({ text: e.answer, usage: e.usage }))
  on('model.complete', () => ({
    value: {
      isAnswered: true as const,
      text: '1. Close demo tasks\n- Push due dates\nRun the briefing\nextra line',
      usage: { input_tokens: 1, output_tokens: 1, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 },
    },
  }))
  on('prompt.submit', ($, e) => {
    sent.push(e.text)
    return { text: e.text } as never
  })

  await $.prompt.submit({ text: 'write the migration' } as never)
  sent.length = 0
  await $.turn.complete({ ...TURN, turnId: 't1' })
  await clock.settle()

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect((await ui.find({ key: 'next-0' }))?.text).toContain('Close demo tasks')
    expect((await ui.find({ key: 'next-1' }))?.text).toContain('Push due dates')
    expect(await ui.find({ key: 'next-3' })).toBeUndefined()
    await ui.unmount()
  }

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  await ui.press({ key: 'next-1' })
  expect(sent).toEqual(['Push due dates'])
  expect(await ui.find({ key: 'next-0' })).toBeUndefined()
  await ui.unmount()
})

test('mem follows claude-mem health: on, then off with the reason', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000_000 })
  // Another mod's note beneath this one, which the band has to keep.
  on('ui.render', { component: 'AbovePrompt' }, ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    return Box({ key: 'theirs', children: [Text({ children: ['note from another mod'] })] })
  })
  mock.env(on, { HOME: '/home/me' })
  let health = { status: 'ok', initialized: true, ai: { lastInteraction: { success: true } } } as object
  on('session.start', () => ({ cwd: '/repo' }))
  on('command.register', () => ({ value: { command: 'enhance' } }) as never)
  on('session.usage', () => ({
    value: { startedAt: 0, context: { window: 1_000_000 }, rateLimits: [] },
  }))
  on('session.model', () => ({ value: 'claude-opus-5-5' }))
  on('fs.read', ($, e) => {
    expect(e.path).toBe('/home/me/.claude-mem/settings.json')
    return { value: JSON.stringify({ CLAUDE_MEM_WORKER_PORT: '37701' }) } as never
  })
  const asked: string[] = []
  on('http.fetch', ($, e) => {
    asked.push(e.url)
    return { value: { status: 200, ok: true, headers: {}, text: JSON.stringify(health) } }
  })

  await $.session.start({ cwd: '/repo', source: 'startup' } as never)
  await clock.settle()
  expect(asked[0]).toBe('http://127.0.0.1:37701/api/health')

  let ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ key: 'mem' }))?.text).toBe('● mem on')
  await ui.unmount()

  health = { status: 'ok', initialized: true, ai: { lastInteraction: { success: false, error: 'quota exceeded' } } }
  await clock.advance(60_000)
  ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ key: 'mem' }))?.text).toBe('○ mem off · AI call failed: quota exceeded')
  await ui.unmount()

  // Capture works, chroma-mcp does not: degraded, not off.
  health = {
    status: 'ok',
    initialized: true,
    ai: { lastInteraction: { success: true } },
    dependencies: {
      degraded: true,
      statuses: [{ dependency: 'uvx', kind: 'vector_search_unavailable', message: 'chroma-mcp prewarm failed' }],
    },
  }
  await clock.advance(60_000)
  ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ key: 'mem' }))?.text).toBe('◐ mem degraded · vector search unavailable')
  await ui.unmount()
})

const USAGE = { input_tokens: 1, output_tokens: 1, cache_creation_input_tokens: 0, cache_read_input_tokens: 0 }

test('enhance rewrites the draft in the prompt box for this project and its skills', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000_000 })
  // Another mod's note beneath this one, which the band has to keep.
  on('ui.render', { component: 'AbovePrompt' }, ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    return Box({ key: 'theirs', children: [Text({ children: ['note from another mod'] })] })
  })
  mock.env(on, { HOME: '/home/me' })
  on('session.start', () => ({ cwd: '/repo' }) as never)
  on('command.register', () => ({ value: { command: 'enhance' } }) as never)
  on('session.usage', () => ({
    value: { startedAt: 0, context: { window: 1_000_000 }, rateLimits: [] },
  }))
  on('session.model', () => ({ value: 'claude-opus-5-5' }))
  on('http.fetch', () => ({
    value: { status: 200, ok: true, headers: {}, text: JSON.stringify({ status: 'ok', initialized: true }) },
  }))
  on('fs.read', ($, e) => {
    if (e.path === '/repo/CLAUDE.md') {
      return { value: '# Teleton\nТесты: .venv/bin/python -m pytest -q' } as never
    }
    return { value: '{}' } as never
  })
  on('command.list', () => ({
    value: [
      { name: 'help', description: 'Show help', source: 'builtin' },
      { name: 'code-review', description: 'Review the current   diff', source: 'plugin' },
    ],
  }) as never)
  let asked = ''
  on('model.complete', ($, e) => {
    asked = `${e.model}\n${e.system ?? ''}\n${e.prompt}`
    return {
      value: {
        isAnswered: true as const,
        text: '```\n/code-review изменений в app/: проверь вход\n```',
        usage: USAGE,
      },
    }
  })
  on('prompt.read', () => ({ value: { text: 'проверь вход', cursor: 12 } }) as never)
  const filled: Array<{ text: string; mode: string }> = []
  on('prompt.fill', ($, e) => {
    filled.push({ text: e.text, mode: e.mode })
    return { isFilled: true }
  })
  const toasts: string[] = []
  on('ui.toast', ($, e) => {
    toasts.push(JSON.stringify(e))
    return { value: undefined } as never
  })

  await $.session.start({ cwd: '/repo', source: 'startup' } as never)
  await clock.settle()

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ key: 'enhance' }))?.text).toBe('enhance')
  await ui.press({ key: 'enhance' })
  await clock.settle()

  // The fence is gone and the rewrite went back over the draft.
  expect(filled).toEqual([{ text: '/code-review изменений в app/: проверь вход', mode: 'replace' }])
  expect(asked).toContain('sonnet')
  expect(asked).toContain('The draft to rewrite:\nпроверь вход')
  expect(asked).toContain('pytest -q')
  expect(asked).toContain('/code-review: Review the current diff')
  expect(asked).not.toContain('/help')
  expect(await ui.find({ key: 'enhance-box' })).toBeUndefined()
  expect(toasts.join(' ')).toContain('Промпт улучшен')
  await ui.unmount()
})

test('where the box cannot be read, enhance takes the draft in the band and waits for send', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000_000 })
  // Another mod's note beneath this one, which the band has to keep.
  on('ui.render', { component: 'AbovePrompt' }, ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    return Box({ key: 'theirs', children: [Text({ children: ['note from another mod'] })] })
  })
  on('session.measure', ($, e) => ({ changed: e.changed }))
  on('prompt.read', () => ({ value: { text: '', cursor: 0 } }) as never)
  // The desktop app draws its own composer.
  on('prompt.fill', () => ({ isFilled: false, refusal: 'no_composer' }) as never)
  on('command.list', () => ({ value: [] }) as never)
  const drafts: string[] = []
  on('model.complete', ($, e) => {
    drafts.push(e.prompt)
    return { value: { isAnswered: true as const, text: 'Добавь тест на выход из аккаунта', usage: USAGE } }
  })
  const sent: string[] = []
  on('prompt.submit', ($, e) => {
    sent.push(e.text)
    return { text: e.text } as never
  })
  await $.session.measure({
    context: { tokens: 1_000, window: 1_000_000, percent: 0 },
    rateLimits: [],
    changed: ['context'],
  } as never)

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    await ui.press({ key: 'enhance' })
    expect(await ui.find({ key: 'enhance-draft' })).toBeDefined()

    await ui.input({ key: 'enhance-draft', text: 'тест на logout' })
    await clock.settle()
    expect(drafts.at(-1)).toContain('The draft to rewrite:\nтест на logout')
    expect((await ui.find({ key: 'enhance-ready' }))?.text).toContain('Добавь тест на выход из аккаунта')

    await ui.press({ key: 'enhance-send' })
    expect(sent.at(-1)).toBe('Добавь тест на выход из аккаунта')
    expect(await ui.find({ key: 'enhance-box' })).toBeUndefined()
    await ui.unmount()
  }
})

test('/enhance takes the draft as its argument; a failed call can be run again', async ($, on) => {
  const clock = mock.clock(on, { now: 1_000_000 })
  // Another mod's note beneath this one, which the band has to keep.
  on('ui.render', { component: 'AbovePrompt' }, ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    return Box({ key: 'theirs', children: [Text({ children: ['note from another mod'] })] })
  })
  on('session.measure', ($, e) => ({ changed: e.changed }))
  on('prompt.read', () => ({ value: { text: '', cursor: 0 } }) as never)
  on('prompt.fill', () => ({ isFilled: false, refusal: 'no_composer' }) as never)
  on('command.list', () => ({ value: [] }) as never)
  let calls = 0
  on('model.complete', () => {
    calls += 1
    return calls === 1
      ? { value: { isAnswered: false as const, reason: 'api-error' as const, status: 529, error: 'overloaded' as never, usage: USAGE } }
      : { value: { isAnswered: true as const, text: 'Почини красный CI в PR', usage: USAGE } }
  })
  await $.session.measure({
    context: { tokens: 1_000, window: 1_000_000, percent: 0 },
    rateLimits: [],
    changed: ['context'],
  } as never)

  const out = await $.command.run({ command: 'enhance', args: 'почини CI' } as never)
  expect(out.text).toBe('Улучшаю промпт…')
  await clock.settle()

  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect((await ui.find({ key: 'enhance-failed' }))?.text).toBe('enhance failed: API error 529')
  await ui.press({ key: 'enhance-again' })
  await clock.settle()
  expect((await ui.find({ key: 'enhance-ready' }))?.text).toContain('Почини красный CI в PR')
  await ui.press({ key: 'enhance-cancel' })
  expect(await ui.find({ key: 'enhance-box' })).toBeUndefined()
  await ui.unmount()
})
