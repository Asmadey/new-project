import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { Assumption, Verdict } from '../types'

const PANE = 'assumptions'
const TITLE = 'Допущения'
const TOOL = 'mcp__assumptions__record'
const MAX_KEPT = 200

const list = atom({ plugin: 'assumptions', key: 'list' } as const, [] as Assumption[])

const TOOL_DESCRIPTION =
  'Record one assumption you just made while working, so the person can confirm or ' +
  'correct it in a side panel. Call it the moment you settle something they did not ' +
  'state and you did not verify. Returns at once; keep working after it.'

const INPUT_SCHEMA = {
  type: 'object',
  properties: {
    assumption: {
      type: 'string',
      description: 'The assumption in one short sentence, in the language of the conversation.',
    },
    basis: {
      type: 'string',
      description: 'Optional: what it rests on, or what depends on it.',
    },
  },
  required: ['assumption'],
}

const PROTOCOL = [
  '# Assumptions panel',
  'The person reviews your assumptions in a side panel (the assumptions mod). Whenever, while ' +
    'working, you settle something they did not state and you did not verify (how to read an ' +
    'ambiguous requirement, a default value, a name or a path, a data format, a library or an ' +
    'approach, the behaviour in an edge case, the scope of a change), call ' +
    `${TOOL} at that moment with the assumption in one short sentence, in the language of ` +
    'the conversation, and what it rests on when that helps. Then keep working: do not stop to ' +
    'ask for confirmation because of it. Record each assumption once; skip what the person said ' +
    'explicitly and what you checked in code, docs or tool output.',
  'A message that begins "Проверка допущений" carries the person\'s verdicts: keep what they ' +
    'confirmed, and redo whatever rested on an assumption they rejected, following their ' +
    'correction; where a rejected one has no correction, ask them what is right before you ' +
    'build on it.',
].join('\n')

const MARK: Record<Verdict, string> = { pending: '?', right: '✓', wrong: '✗' }

function nextId(items: readonly Assumption[]): string {
  const last = items.at(-1)
  return `A${last ? Number(last.id.slice(1)) + 1 : 1}`
}

function plural(n: number, one: string, few: string, many: string): string {
  const tens = n % 100
  const units = n % 10
  if (tens >= 11 && tens <= 14) return many
  if (units === 1) return one
  if (units >= 2 && units <= 4) return few
  return many
}

export const register: Register = on => {
  // What the person typed into a correction field and has not saved with Enter.
  // Read back at draw time so a redraw (a new assumption arriving) keeps it.
  const drafts = new Map<string, string>()

  // The verdict a row goes out with: typed text alone already means "wrong".
  const effective = (a: Assumption): { verdict: Verdict; correction: string } => {
    const correction = (drafts.get(a.id) ?? a.correction).trim()
    const verdict = a.verdict === 'pending' && correction !== '' ? 'wrong' : a.verdict
    return { verdict, correction }
  }

  on('session.start', async ($, e, next) => {
    await $.tool.register({
      name: 'record',
      description: TOOL_DESCRIPTION,
      inputSchema: INPUT_SCHEMA,
      isDeferred: false,
    })
    await $.command.register({
      name: 'assumptions',
      description: 'Открыть панель допущений Claude',
    })

    return next(e)
  })

  on('command.run', { command: 'assumptions' }, async $ => {
    await $.ui.open({ id: PANE, title: TITLE, focus: true })

    return { text: 'Панель допущений открыта.' }
  })

  on('prompt.compose', async ($, e, next) => {
    const composed = await next(e)

    return {
      sections: [
        ...composed.sections.filter(s => s.id !== 'assumptions:protocol'),
        { id: 'assumptions:protocol', text: PROTOCOL, scope: 'session' as const },
      ],
    }
  })

  // Recording touches nothing outside this session's panel, so it never asks.
  on('tool.check', { tool: TOOL }, () => ({ decision: 'allow' as const })).catch(($, e, next) =>
    next(e),
  )

  on('tool.call', { tool: TOOL }, async ($, e) => {
    const args = e as unknown as Record<string, unknown>
    const text = typeof args.assumption === 'string' ? args.assumption.trim() : ''
    if (text === '') {
      return { deny: 'Pass the assumption as a non-empty string in `assumption`.' }
    }
    const basis = typeof args.basis === 'string' ? args.basis.trim() : ''
    const at = await $.clock.now()

    let id = ''
    await update($, list, items => {
      const same = items.find(a => !a.isSent && a.text === text)
      if (same) {
        id = same.id
        return items
      }
      id = nextId(items)
      const fresh: Assumption = {
        id,
        text,
        basis,
        at,
        verdict: 'pending',
        correction: '',
        isSent: false,
      }
      return [...items, fresh].slice(-MAX_KEPT)
    })

    return {
      result:
        `Recorded as ${id}. Keep working; the person reviews assumptions in the side ` +
        'panel and sends verdicts when they are ready.',
    }
  }).catch(($, e, next) =>
    next.called ? next(e) : { deny: 'The assumptions panel could not record it; go on without it.' },
  )

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)

    const items = await read($, list)
    const open = items.filter(a => !a.isSent)
    if (open.length === 0) return next(e)

    const { Box, Button, Text } = $.ui.resolve(e)
    const waiting = open.filter(a => effective(a).verdict === 'pending').length
    const ready = open.length - waiting

    const label: Array<string | ReturnType<typeof Text>> = [`◆ Допущения: ${open.length}`]
    if (waiting > 0) label.push(<Text color="warning">{` · ждут ответа ${waiting}`}</Text>)
    if (ready > 0) label.push(<Text color="success">{` · к отправке ${ready}`}</Text>)

    // A tree here replaces what the mods after this one draw in the band;
    // theirs goes underneath so both show.
    const theirs = await next(e)

    return (
      <Box flexDirection="column">
        <Box flexDirection="row">
          <Button
            key="open"
            plain
            hotkey="a"
            onPress={async () => {
              const isUp = (await $.ui.panes()).some(pane => pane.id === PANE)
              if (isUp) await $.ui.close({ id: PANE })
              else await $.ui.open({ id: PANE, title: TITLE, focus: true })
            }}
          >
            {label}
          </Button>
        </Box>
        {theirs}
      </Box>
    )
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const table = $.ui.resolve(e)
    const { Box, Button, Text } = table
    const Input = 'Input' in table ? table.Input : undefined

    const items = await read($, list)
    const open = items.filter(a => !a.isSent).reverse()
    const sent = items.filter(a => a.isSent).reverse()
    const waiting = open.filter(a => effective(a).verdict === 'pending').length
    const ready = open.length - waiting

    const setVerdict = (id: string, verdict: Verdict) =>
      update($, list, all =>
        all.map((a): Assumption =>
          a.id === id ? { ...a, verdict: a.verdict === verdict ? 'pending' : verdict } : a,
        ),
      )

    const saveCorrection = (id: string, value: string) => {
      drafts.delete(id)
      const correction = value.trim()
      return update($, list, all =>
        all.map((a): Assumption =>
          a.id === id
            ? { ...a, correction, verdict: correction !== '' ? 'wrong' : a.verdict }
            : a,
        ),
      )
    }

    const restAreRight = () =>
      update($, list, all =>
        all.map((a): Assumption =>
          !a.isSent && effective(a).verdict === 'pending' ? { ...a, verdict: 'right' } : a,
        ),
      )

    const send = async () => {
      const current = await read($, list)
      const outgoing = current
        .filter(a => !a.isSent)
        .map(a => ({ a, ...effective(a) }))
        .filter(row => row.verdict !== 'pending')
      if (outgoing.length === 0) {
        $.ui.toast('Отметьте хотя бы одно допущение: «Верно» или «Неверно».')
        return
      }

      const lines = outgoing.map(({ a, verdict, correction }) => {
        if (verdict === 'right') return `✓ ${a.id} «${a.text}» — верно.`
        if (correction !== '') return `✗ ${a.id} «${a.text}» — неверно. Поправка: ${correction}`
        return `✗ ${a.id} «${a.text}» — неверно, поправки нет: спроси меня, как правильно.`
      })
      const ids = new Set(outgoing.map(row => row.a.id))
      for (const id of ids) drafts.delete(id)

      await update($, list, all =>
        all.map((a): Assumption => {
          const row = outgoing.find(o => o.a.id === a.id)
          return row
            ? { ...a, verdict: row.verdict, correction: row.correction, isSent: true }
            : a
        }),
      )
      await $.prompt.submit({ text: ['Проверка допущений:', ...lines].join('\n'), asUser: true })
    }

    const summary =
      open.length === 0
        ? 'Новых допущений нет.'
        : `${open.length} ${plural(open.length, 'допущение', 'допущения', 'допущений')} · ` +
          `ждут ответа ${waiting} · к отправке ${ready}`

    return (
      <Box flexDirection="column" gap={1}>
        <Text dimColor>{summary}</Text>
        {open.map(a => {
          const { verdict } = effective(a)
          return (
            <Box key={`row-${a.id}`} flexDirection="column">
              <Box flexDirection="row" gap={1}>
                <Text bold color={verdict === 'wrong' ? 'error' : verdict === 'right' ? 'success' : undefined}>
                  {`${MARK[verdict]} ${a.id}`}
                </Text>
                <Box flexShrink={1}>
                  <Text wrap="wrap">{a.text}</Text>
                </Box>
              </Box>
              {a.basis !== '' ? (
                <Box marginLeft={2}>
                  <Text dimColor wrap="wrap">{a.basis}</Text>
                </Box>
              ) : null}
              <Box flexDirection="row" gap={1} marginLeft={2}>
                <Button
                  key={`right-${a.id}`}
                  label="Верно"
                  variant={a.verdict === 'right' ? 'primary' : undefined}
                  onPress={() => setVerdict(a.id, 'right')}
                />
                <Button
                  key={`wrong-${a.id}`}
                  label="Неверно"
                  variant={a.verdict === 'wrong' ? 'primary' : undefined}
                  onPress={() => setVerdict(a.id, 'wrong')}
                />
              </Box>
              {Input !== undefined ? (
                <Box marginLeft={2}>
                  <Input
                    key={`fix-${a.id}`}
                    placeholder="Как правильно? Enter — сохранить"
                    submitLabel="сохранить"
                    value={drafts.get(a.id) ?? a.correction}
                    onInput={value => {
                      drafts.set(a.id, value)
                    }}
                    onSubmit={value => {
                      void saveCorrection(a.id, value)
                    }}
                  />
                </Box>
              ) : null}
            </Box>
          )
        })}
        {open.length > 0 ? (
          <Box flexDirection="row" gap={1}>
            <Button key="send" variant="primary" hotkey="s" label={`Отправить Claude (${ready})`} onPress={send} />
            {waiting > 0 ? (
              <Button key="rest-right" hotkey="v" label="Остальные верны" onPress={restAreRight} />
            ) : null}
          </Box>
        ) : null}
        {sent.length > 0 ? (
          <Box key="sent" flexDirection="column">
            <Text dimColor>Уже отправлено:</Text>
            {sent.map(a => (
              <Box key={`sent-${a.id}`} marginLeft={2}>
                <Text dimColor wrap="wrap">{`${MARK[a.verdict]} ${a.id} ${a.text}`}</Text>
              </Box>
            ))}
          </Box>
        ) : null}
      </Box>
    )
  })
}
