import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register, SessionRateLimit } from 'claude-code'

import type { Enhance, Meter, Rec } from '../types'

const meter = atom({ plugin: 'session-band', key: 'meter' } as const, null)
const lastRequestAt = atom({ plugin: 'session-band', key: 'lastRequestAt' } as const, null)
const model = atom({ plugin: 'session-band', key: 'model' } as const, null)
const rec = atom({ plugin: 'session-band', key: 'rec' } as const, null)
const suggestions = atom({ plugin: 'session-band', key: 'suggestions' } as const, [] as string[])
const enhance = atom({ plugin: 'session-band', key: 'enhance' } as const, null as Enhance | null)

// Input price, $ per million tokens (claude-api skill, cached 2026-10-06).
// Writing the cache costs 2x that for the 1-hour TTL and 1.25x for 5 minutes.
const INPUT_USD_PER_MTOK: ReadonlyArray<readonly [RegExp, number]> = [
  [/fable|mythos/, 10],
  [/opus-5-5/, 4],
  [/opus/, 5],
  [/sonnet-4/, 3],
  [/sonnet/, 2],
  [/haiku-5-5/, 0.1],
  [/haiku/, 1],
]

const SUGGEST_SYSTEM =
  'You predict what the user will most likely ask a coding agent to do next. ' +
  'Reply with exactly three lines. Each line is one short imperative instruction, ' +
  'at most 60 characters, that the user could send as their next prompt, written ' +
  'in the language of the conversation. No numbering, no quotes, no commentary.'

const ENHANCE_SYSTEM =
  'You rewrite a rough request the user is about to send to a coding agent (Claude Code) ' +
  'into a clear, specific prompt that fits the current project and the skills and commands ' +
  'installed there. Keep the user\'s intent and their language exactly; never invent ' +
  'requirements, facts, files or numbers. Make explicit what the draft implies: the goal, the ' +
  'scope, constraints and the expected result or check. Name files, modules, documents or ' +
  'conventions of the project only when the context shows them. When an installed skill or ' +
  'slash command fits the task, name it so the agent uses it (start with /command when it is ' +
  'a command). Turn what the draft leaves open into a question for the agent instead of ' +
  'guessing. Be concise, usually 3 to 10 lines; no preamble, no quotes, no headings. Reply ' +
  'with the rewritten prompt only.'

function inputPrice(modelId: string, tokens: number): number | undefined {
  // Haiku 5.5 charges its higher rate past 100K tokens of prompt.
  if (/haiku-5-5/.test(modelId) && tokens > 100_000) return 0.5
  return INPUT_USD_PER_MTOK.find(([re]) => re.test(modelId))?.[1]
}

function fmtTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000) return `${Math.round(n / 1_000)}k`
  return String(n)
}

function fmtClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1_000))
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${pad(Math.floor(total / 60))}:${pad(total % 60)}`
}

function fmtUsd(n: number): string {
  return `$${n.toFixed(2)}`
}

function limitLabel(kind: string): string {
  if (kind === 'five_hour') return '5h'
  if (kind === 'seven_day') return 'week'
  if (kind === 'spend_limit') return 'spend'
  return kind
}

function meterFrom(e: {
  context: { tokens?: number }
  rateLimits: SessionRateLimit[]
  cost?: { usd: number }
}): Meter {
  const pct = (kind: string) => e.rateLimits.find(l => l.kind === kind)?.percentUsed
  return {
    ctxTokens: e.context.tokens,
    fiveHour: pct('five_hour'),
    week: pct('seven_day'),
    costUsd: e.cost?.usd,
  }
}

function clip(text: string, max: number): string {
  return text.length <= max ? text : `${text.slice(0, max)}…`
}

function cleanSuggestion(line: string): string {
  return line
    .trim()
    .replace(/^(\d+[.)]|[-*•])\s*/, '')
    .replace(/^["«']|["»']$/g, '')
    .trim()
}

// A model may still wrap its rewrite in a fence or quotes.
function cleanEnhanced(text: string): string {
  return text
    .trim()
    .replace(/^```[a-z]*\n([\s\S]*?)\n```$/, '$1')
    .replace(/^["«]([\s\S]*)["»]$/, '$1')
    .trim()
}

function healthReason(text: string): Rec {
  let body: {
    status?: string
    initialized?: boolean
    dependencies?: { degraded?: boolean; statuses?: Array<{ kind?: string; dependency?: string }> }
    ai?: { lastInteraction?: { success?: boolean; error?: unknown } }
  }
  try {
    body = JSON.parse(text)
  } catch {
    return { isOn: false, reason: 'bad health reply' }
  }
  if (body.status !== 'ok') return { isOn: false, reason: `status ${body.status ?? '?'}` }
  if (body.initialized === false) return { isOn: false, reason: 'initializing' }
  const last = body.ai?.lastInteraction
  if (last?.success === false) {
    const why = typeof last.error === 'string' ? `: ${clip(last.error, 40)}` : ''
    return { isOn: false, reason: `AI call failed${why}` }
  }
  // Observations are still captured; what is down is named by the worker.
  if (body.dependencies?.degraded) {
    const first = body.dependencies.statuses?.[0]
    const what = first?.kind ?? first?.dependency ?? 'degraded'
    return { isOn: true, isDegraded: true, reason: what.replace(/_/g, ' ') }
  }
  return { isOn: true }
}

/** What the enhance functions share with the hooks: the module's own, lost on reload. */
type EnhanceCtx = {
  model: string
  cwd: string
  lastPrompt: string
  lastAnswer: string
  /** The call in flight: cancel aborts it, a newer run supersedes it. */
  stop: AbortController | null
}

// What the rewrite is fitted to: the project's own instructions, the skills
// and commands this session offers, and where the conversation stands.
async function enhanceContext($: EngineInterface, ctx: EnhanceCtx): Promise<string> {
  const parts: string[] = []
  if (ctx.cwd !== '') {
    parts.push(`Project folder: ${ctx.cwd}`)
    try {
      parts.push(`CLAUDE.md of the project:\n${clip(await $.fs.read(`${ctx.cwd}/CLAUDE.md`), 8_000)}`)
    } catch {
      // No CLAUDE.md: the folder name and the skills still help.
    }
  }
  try {
    const offered = (await $.command.list())
      .filter(c => c.source !== 'builtin' && c.name !== 'enhance')
      .slice(0, 150)
      .map(c => `/${c.name}: ${clip(c.description.replace(/\s+/g, ' '), 160)}`)
    if (offered.length > 0) parts.push(`Installed skills and commands:\n${offered.join('\n')}`)
  } catch {
    // Without the list the rewrite names no skill.
  }
  if (ctx.lastPrompt !== '') parts.push(`The user's previous request:\n${clip(ctx.lastPrompt, 1_500)}`)
  if (ctx.lastAnswer !== '') parts.push(`The agent's last answer:\n${clip(ctx.lastAnswer, 2_500)}`)
  return parts.join('\n\n')
}

// `fromBox`: the draft was read off the prompt box, so the rewrite may go
// back over it. Otherwise it goes there only while the box is empty.
async function enhanceDraft($: EngineInterface, ctx: EnhanceCtx, draft: string, fromBox: boolean) {
  const text = draft.trim()
  if (text === '') {
    await update($, enhance, (): Enhance => ({ status: 'editing' }))
    return
  }
  ctx.stop?.abort()
  const mine = new AbortController()
  ctx.stop = mine
  await update($, enhance, (): Enhance => ({ status: 'working', draft: text }))

  const context = await enhanceContext($, ctx)
  const reply = await $.model.complete(
    {
      model: ctx.model,
      system: ENHANCE_SYSTEM,
      prompt: `${context}\n\nThe draft to rewrite:\n${text}`,
      maxTokens: 2_000,
      timeoutMs: 90_000,
    },
    { signal: mine.signal },
  )
  if (ctx.stop !== mine) return
  ctx.stop = null

  if (!reply.isAnswered) {
    const reason =
      reply.reason === 'api-error' ? `API error ${reply.status ?? ''}`.trim() : reply.reason
    await update($, enhance, (): Enhance => ({ status: 'failed', draft: text, reason }))
    return
  }
  const improved = cleanEnhanced(reply.text)
  if (improved === '') {
    await update($, enhance, (): Enhance => ({ status: 'failed', draft: text, reason: 'empty-reply' }))
    return
  }

  const isBoxFree = fromBox || (await $.prompt.read()).text.trim() === ''
  const filled = isBoxFree ? await $.prompt.fill({ text: improved, mode: 'replace' }) : null
  if (filled?.isFilled) {
    await update($, enhance, () => null)
    $.ui.toast('Промпт улучшен: проверьте его в поле ввода и отправьте')
    return
  }
  await update($, enhance, (): Enhance => ({ status: 'ready', draft: text, text: improved }))
}

async function pressEnhance($: EngineInterface, ctx: EnhanceCtx) {
  const box = await $.prompt.read()
  await enhanceDraft($, ctx, box.text, box.text.trim() !== '')
}

async function cancelEnhance($: EngineInterface, ctx: EnhanceCtx) {
  ctx.stop?.abort()
  ctx.stop = null
  await update($, enhance, () => null)
}

export const register: Register = (on, options) => {
  // The hour-long cache, counted down from a minute short of its end.
  const timerMs = (Number(options.cacheTimerMinutes ?? 59) || 59) * 60_000
  const writeMultiplier = timerMs > 5 * 60_000 ? 2 : 1.25
  const suggestNext = options.suggestNext !== false
  const suggestModel = String(options.suggestModel || 'haiku')
  const handoffPrompt = String(options.handoffPrompt || 'Сделай handoff этой сессии.')
  const enhanceModel = String(options.enhanceModel || 'sonnet')
  const memHealthUrl = String(options.memHealthUrl || '')

  let lastPrompt = ''
  // The main thread's newest finished turn; a prompt since clears it, and
  // suggestions that arrive for any other turn are dropped.
  let latestTurnId = ''
  const ctx: EnhanceCtx = { model: enhanceModel, cwd: '', lastPrompt: '', lastAnswer: '', stop: null }

  on('session.start', async ($, e, next) => {
    const result = await next(e)
    ctx.cwd = e.cwd
    await $.command.register({
      name: 'enhance',
      description: 'Улучшить черновик промпта под этот проект и его навыки',
      argumentHint: '<черновик промпта>',
    })

    const usage = await $.session.usage()
    await update($, meter, () => meterFrom(usage))
    // The rewrite price is known before the first turn reports who answered.
    const sessionModel = await $.session.model().catch(() => undefined)
    if (sessionModel) await update($, model, m => m ?? sessionModel)

    let healthUrl = memHealthUrl
    if (healthUrl === '') {
      let host = '127.0.0.1'
      let port = '37777'
      try {
        const home = await $.env.get('HOME')
        const settings = JSON.parse(await $.fs.read(`${home}/.claude-mem/settings.json`))
        host = settings.CLAUDE_MEM_WORKER_HOST || host
        port = settings.CLAUDE_MEM_WORKER_PORT || port
      } catch {
        // No settings file: claude-mem's defaults.
      }
      healthUrl = `http://${host}:${port}/api/health`
    }

    const pollHealth = async () => {
      let state: Rec
      try {
        const res = await $.http.fetch(healthUrl)
        state = res.ok ? healthReason(res.text) : { isOn: false, reason: `HTTP ${res.status}` }
      } catch {
        state = { isOn: false, reason: 'worker down' }
      }
      const was = await read($, rec)
      if (JSON.stringify(was) !== JSON.stringify(state)) {
        await update($, rec, () => state)
      }
    }
    void pollHealth()
    $.clock.every(60_000, () => void pollHealth())
    // The cache timer ticks once a second.
    $.clock.every(1_000, () => $.ui.invalidate('ui.render'))

    return result
  })

  on('session.measure', async ($, e, next) => {
    await update($, meter, () => meterFrom(e))
    return next(e)
  })

  on('session.end', async ($, e, next) => {
    if (e.reason === 'clear') {
      await update($, lastRequestAt, () => null)
      await update($, suggestions, () => [])
    }
    return next(e)
  })

  on('command.run', { command: 'enhance' }, async ($, e) => {
    const draft = e.args.trim()
    if (draft === '') {
      await update($, enhance, (): Enhance => ({ status: 'editing' }))
      return { text: 'Впишите черновик в поле enhance над строкой ввода и нажмите Enter.' }
    }
    // Off the command's own dispatch, so its line shows before the model answers.
    $.clock.after(0, () => void enhanceDraft($, ctx, draft, false))
    return { text: 'Улучшаю промпт…' }
  })

  on('prompt.submit', async ($, e, next) => {
    if (!e.text.startsWith('/enhance')) {
      lastPrompt = e.text
      ctx.lastPrompt = e.text
      // Whatever goes out, a rewrite still waiting is stale now.
      if ((await read($, enhance))?.status !== 'working') await update($, enhance, () => null)
    }
    latestTurnId = ''
    await update($, suggestions, () => [])
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    if (e.agentId !== undefined) return result

    latestTurnId = e.turnId
    if (e.answer.trim() !== '') ctx.lastAnswer = e.answer
    const answeredBy = e.usage?.model ?? result.usage?.model
    const endedAt = await $.clock.now()
    await update($, lastRequestAt, () => endedAt)
    if (answeredBy) await update($, model, () => answeredBy)

    if (suggestNext && e.reason === 'answer' && e.answer.trim() !== '') {
      const turnId = e.turnId
      const prompt = lastPrompt
      const answer = e.answer
      // Off the turn's own dispatch, so the answer is not held up by this call.
      $.clock.after(0, async () => {
        const reply = await $.model.complete({
          model: suggestModel,
          system: SUGGEST_SYSTEM,
          prompt: `User asked:\n${clip(prompt, 3_000)}\n\nAgent answered:\n${clip(answer, 6_000)}`,
          maxTokens: 300,
          effort: 'low',
          timeoutMs: 30_000,
        })
        if (!reply.isAnswered || turnId !== latestTurnId) return
        const items = reply.text.split('\n').map(cleanSuggestion).filter(Boolean).slice(0, 3)
        await update($, suggestions, () => items)
      })
    }
    return result
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)

    const m = await read($, meter)
    const last = await read($, lastRequestAt)
    const modelId = await read($, model)
    const recState = await read($, rec)
    const items = await read($, suggestions)
    const enh = await read($, enhance)
    const now = await $.clock.now()

    const table = $.ui.resolve(e)
    const { Box, Button, Text } = table
    const Input = 'Input' in table ? table.Input : undefined

    const segments: Array<{ key: string; text: string; color?: string; dim?: boolean }> = []

    // Every request of a running turn refreshes the cache, so the timer holds
    // at its start until the turn ends.
    let isCold = false
    if (e.props.isWorking) {
      segments.push({ key: 'cache', text: `● cache ${fmtClock(timerMs)}`, color: 'success' })
    } else if (last !== null) {
      const leftMs = timerMs - (now - last)
      if (leftMs <= 0) {
        isCold = true
        segments.push({ key: 'cache', text: `○ cache ${fmtClock(0)}`, color: 'error' })
      } else {
        const color = leftMs <= 10 * 60_000 ? 'warning' : 'success'
        segments.push({ key: 'cache', text: `● cache ${fmtClock(leftMs)}`, color })
      }
    }

    if (recState !== null) {
      segments.push(
        !recState.isOn
          ? { key: 'mem', text: `○ mem off · ${recState.reason ?? 'claude-mem'}`, color: 'error' }
          : recState.isDegraded
            ? { key: 'mem', text: `◐ mem degraded · ${recState.reason}`, color: 'warning' }
            : { key: 'mem', text: '● mem on', color: 'success' },
      )
    }

    const tokens = m?.ctxTokens
    if (tokens !== undefined) {
      segments.push({ key: 'ctx', text: `ctx ${fmtTokens(tokens)}` })
      const price = modelId ? inputPrice(modelId, tokens) : undefined
      if (price !== undefined) {
        const rewrite = (tokens / 1_000_000) * price * writeMultiplier
        segments.push({
          key: 'rewrite',
          text: `rewrite ≈ ${fmtUsd(rewrite)}`,
          color: isCold ? 'warning' : undefined,
        })
      }
    }

    const limits = [
      m?.fiveHour !== undefined ? `5h ${Math.round(m.fiveHour)}%` : undefined,
      m?.week !== undefined ? `week ${Math.round(m.week)}%` : undefined,
    ].filter((s): s is string => s !== undefined)
    if (limits.length > 0) segments.push({ key: 'limits', text: limits.join(' · ') })

    if (m?.costUsd !== undefined) segments.push({ key: 'cost', text: `session ${fmtUsd(m.costUsd)}` })

    if (segments.length === 0 && items.length === 0 && enh === null) return next(e)

    // A tree here replaces what the mods after this one draw in the band;
    // theirs goes underneath so both show.
    const theirs = await next(e)

    return (
      <Box flexDirection="column">
        <Box flexDirection="row" justifyContent="space-between">
          <Box key="meter" flexDirection="row" flexWrap="wrap" flexShrink={1}>
            {segments.flatMap((s, i) => [
              i > 0 ? <Text dimColor>{' | '}</Text> : null,
              <Box key={s.key}>
                <Text color={s.color} dimColor={s.color === undefined}>
                  {s.text}
                </Text>
              </Box>,
            ])}
          </Box>
          <Box key="actions" flexDirection="row" gap={2}>
            <Button
              key="enhance"
              plain
              hotkey="e"
              label="enhance"
              onPress={() => pressEnhance($, ctx)}
            />
            <Button
              key="handoff"
              plain
              hotkey="h"
              label="handoff"
              onPress={() => $.prompt.submit({ text: handoffPrompt, asUser: true })}
            />
          </Box>
        </Box>
        {enh !== null ? (
          <Box key="enhance-box" flexDirection="column">
            {enh.status === 'editing' && Input !== undefined ? (
              <Input
                key="enhance-draft"
                label="enhance: "
                placeholder="черновик промпта, Enter: улучшить"
                submitLabel="enhance"
                autoFocus
                onSubmit={value => {
                  void enhanceDraft($, ctx, value, false)
                }}
              />
            ) : null}
            {enh.status === 'editing' && Input === undefined ? (
              <Text dimColor>{'enhance: впишите черновик командой /enhance <текст>'}</Text>
            ) : null}
            {enh.status === 'working' ? (
              <Box key="enhance-working">
                <Text color="warning">{`enhancing with ${enhanceModel}…`}</Text>
              </Box>
            ) : null}
            {enh.status === 'failed' ? (
              <Box key="enhance-failed">
                <Text color="error">{`enhance failed: ${enh.reason}`}</Text>
              </Box>
            ) : null}
            {enh.status === 'ready' ? (
              <Box key="enhance-ready" flexDirection="column">
                <Text dimColor>enhanced:</Text>
                <Box marginLeft={2}>
                  <Text wrap="wrap">{enh.text}</Text>
                </Box>
              </Box>
            ) : null}
            <Box key="enhance-actions" flexDirection="row" gap={2} marginLeft={2}>
              {enh.status === 'ready' ? (
                <Button
                  key="enhance-send"
                  plain
                  hotkey="s"
                  label="send"
                  onPress={async () => {
                    const current = await read($, enhance)
                    if (current?.status !== 'ready') return
                    await update($, enhance, () => null)
                    await $.prompt.submit({ text: current.text, asUser: true })
                  }}
                />
              ) : null}
              {enh.status === 'ready' || enh.status === 'failed' ? (
                <Button
                  key="enhance-again"
                  plain
                  hotkey="r"
                  label="again"
                  onPress={async () => {
                    const current = await read($, enhance)
                    if (current?.status === 'ready' || current?.status === 'failed') {
                      await enhanceDraft($, ctx, current.draft, false)
                    }
                  }}
                />
              ) : null}
              <Button
                key="enhance-cancel"
                plain
                hotkey="x"
                label="cancel"
                onPress={() => cancelEnhance($, ctx)}
              />
            </Box>
          </Box>
        ) : null}
        {items.length > 0 ? (
          <Box key="next" flexDirection="column">
            <Text dimColor>next:</Text>
            {items.map((item, i) => (
              <Box key={`next-${i}`} marginLeft={2}>
                <Button
                  key={`next-${i}`}
                  plain
                  hotkey={String(i + 1)}
                  label={item}
                  onPress={async () => {
                    await update($, suggestions, () => [])
                    await $.prompt.submit({ text: item, asUser: true })
                  }}
                />
              </Box>
            ))}
            <Box marginLeft={2}>
              <Button
                key="dismiss"
                plain
                hotkey="0"
                label="dismiss"
                role="dismiss"
                onPress={() => update($, suggestions, () => [])}
              />
            </Box>
          </Box>
        ) : null}
        {theirs ?? null}
      </Box>
    )
  })
}
