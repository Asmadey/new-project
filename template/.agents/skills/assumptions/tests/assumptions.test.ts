import { expect, mock, test } from 'claude-code/testing'
import type { TestBody } from 'claude-code/testing'

const TOOL = 'mcp__assumptions__record'

const BAND = {
  plugin: 'assumptions',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isWorking: true,
    maxRows: 20,
    bodyColumns: 100,
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const

const PANE = {
  plugin: 'assumptions',
  component: 'Pane',
  requestId: 'assumptions',
  props: {
    title: 'Допущения',
    isFocused: true,
    bodyColumns: 60,
    placement: 'dock',
    scroll: { offset: 0, bodyRows: 40 },
    view: {},
  },
} as const

// What another mod (or the engine) draws in the band beneath this one; the
// band has to keep it.
function theirs(on: Parameters<TestBody>[1]) {
  on('ui.render', { component: 'AbovePrompt' }, ($, e) => {
    const { Box, Text } = $.ui.resolve(e)
    return Box({ key: 'theirs', children: [Text({ children: ['note from another mod'] })] })
  })
}

test('Claude records, the person marks and corrects, the verdicts go back as a prompt', async ($, on) => {
  mock.clock(on, { now: 1_000_000 })
  theirs(on)
  const sent: string[] = []
  on('prompt.submit', ($, e) => {
    sent.push(e.text)
    return { text: e.text } as never
  })

  const first = await $.tool.call({
    tool: TOOL,
    assumption: 'Список допущений живёт только в этой сессии',
    basis: 'про хранение ничего не сказано',
  } as never)
  expect(String(first.result)).toContain('A1')
  await $.tool.call({ tool: TOOL, assumption: 'Интерфейс на русском' } as never)
  await $.tool.call({ tool: TOOL, assumption: 'Отправка ждёт конца текущего хода' } as never)
  // The same assumption twice is one row.
  const again = await $.tool.call({ tool: TOOL, assumption: 'Интерфейс на русском' } as never)
  expect(String(again.result)).toContain('A2')

  for (const surface of ['terminal', 'desktop'] as const) {
    const band = await $.ui.mount({ ...BAND, surface })
    expect((await band.find({ key: 'open' }))?.text).toContain('Допущения: 3')
    expect((await band.find({ key: 'open' }))?.text).toContain('ждут ответа 3')
    expect((await band.find({ key: 'theirs' }))?.text).toBe('note from another mod')
    await band.unmount()

    const pane = await $.ui.mount({ ...PANE, surface })
    expect((await pane.find({ key: 'row-A1' }))?.text).toContain('живёт только в этой сессии')
    expect((await pane.find({ key: 'row-A1' }))?.text).toContain('про хранение ничего не сказано')
    expect(await pane.find({ key: 'fix-A3' })).toBeDefined()
    await pane.unmount()
  }

  const pane = await $.ui.mount({ ...PANE, surface: 'desktop' })
  await pane.press({ key: 'right-A1' })
  // Typing a correction and pressing Enter rejects the assumption by itself.
  await pane.input({ key: 'fix-A2', text: 'Интерфейс на английском' })
  await pane.press({ key: 'send' })

  expect(sent).toHaveLength(1)
  expect(sent[0]).toContain('Проверка допущений:')
  expect(sent[0]).toContain('✓ A1')
  expect(sent[0]).toContain('✗ A2 «Интерфейс на русском» — неверно. Поправка: Интерфейс на английском')
  // Not reviewed yet: stays in the panel and out of the message.
  expect(sent[0]).not.toContain('A3')
  expect(await pane.find({ key: 'right-A1' })).toBeUndefined()
  expect(await pane.find({ key: 'right-A3' })).toBeDefined()
  expect((await pane.find({ key: 'sent' }))?.text).toContain('✗ A2')
  await pane.unmount()

  const band = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await band.find({ key: 'open' }))?.text).toContain('Допущения: 1')
  await band.unmount()
})

test('a rejection without a correction asks Claude to ask back; the rest can be accepted at once', async ($, on) => {
  mock.clock(on, { now: 1_000_000 })
  const sent: string[] = []
  on('prompt.submit', ($, e) => {
    sent.push(e.text)
    return { text: e.text } as never
  })
  await $.tool.call({ tool: TOOL, assumption: 'Порт 8000' } as never)
  await $.tool.call({ tool: TOOL, assumption: 'Postgres, не SQLite' } as never)
  await $.tool.call({ tool: TOOL, assumption: 'Тесты на pytest' } as never)

  const pane = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await pane.press({ key: 'wrong-A1' })
  await pane.press({ key: 'rest-right' })
  await pane.press({ key: 'send' })

  expect(sent[0]).toContain('✗ A1 «Порт 8000» — неверно, поправки нет: спроси меня, как правильно.')
  expect(sent[0]).toContain('✓ A2')
  expect(sent[0]).toContain('✓ A3')
  expect(await pane.find({ key: 'send' })).toBeUndefined()
  await pane.unmount()
})

test('the protocol rides at the end of the system prompt and the tool never asks', async ($, on) => {
  mock.clock(on, { now: 1_000_000 })
  on('prompt.compose', () => ({
    sections: [{ id: 'intro', text: 'You are Claude.', scope: 'shared' as const }],
  }))
  const { sections } = await $.prompt.compose({
    model: 'claude-opus-5-5',
    promptModel: 'claude-opus-5-5',
    surfaces: ['desktop'],
    tools: [TOOL],
    outputStyle: null,
    traits: [],
  })
  expect(sections.map(s => s.id)).toEqual(['intro', 'assumptions:protocol'])
  expect(sections[1]?.scope).toBe('session')
  expect(sections[1]?.text).toContain(TOOL)

  const { decision } = await $.tool.check({ tool: TOOL, input: { assumption: 'x' } })
  expect(decision).toBe('allow')

  const empty = await $.tool.call({ tool: TOOL, assumption: '   ' } as never)
  expect(empty.deny).toContain('assumption')
})

test('the session registers the tool in the prompt list, and the band opens the pane', async ($, on) => {
  mock.clock(on, { now: 1_000_000 })
  theirs(on)
  const registered: Array<Record<string, unknown>> = []
  on('session.start', () => ({ cwd: '/repo' }) as never)
  on('tool.register', ($, e) => {
    registered.push(e as never)
    return { value: { tool: TOOL } } as never
  })
  on('command.register', () => ({ value: { command: 'assumptions' } }) as never)
  const opened: string[] = []
  on('ui.panes', () => ({ value: [] }) as never)
  on('ui.open', ($, e) => {
    opened.push(e.id)
    return { value: { isPlaced: true } } as never
  })

  await $.session.start({ cwd: '/repo', source: 'startup' } as never)
  expect(registered[0]).toMatchObject({ name: 'record', isDeferred: false })

  await $.tool.call({ tool: TOOL, assumption: 'Нужна кнопка над полем ввода' } as never)
  const band = await $.ui.mount({ ...BAND, surface: 'terminal' })
  await band.press({ key: 'open' })
  expect(opened).toEqual(['assumptions'])
  await band.unmount()
})
