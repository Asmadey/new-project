/** The status line's figures, as the last `session.measure` had them. */
export type Meter = {
  ctxTokens?: number
  fiveHour?: number
  week?: number
  costUsd?: number
}

/**
 * Whether claude-mem is capturing, and why not when it is not. `isDegraded`:
 * capture works but a dependency does not (vector search, say).
 */
export type Rec = { isOn: boolean; isDegraded?: boolean; reason?: string }

/**
 * The enhance button's run: a field for the draft where the prompt box cannot
 * be read (the desktop app draws its own), the model at work, the rewrite
 * waiting for send where the box cannot take it, or why it failed.
 */
export type Enhance =
  | { status: 'editing' }
  | { status: 'working'; draft: string }
  | { status: 'ready'; draft: string; text: string }
  | { status: 'failed'; draft: string; reason: string }

declare module 'claude-code' {
  interface PluginState {
    'session-band': {
      meter: Meter | null
      /** When the main thread's last model request ended, ms since epoch. */
      lastRequestAt: number | null
      /** The model that answered last, for the cache-write price. */
      model: string | null
      rec: Rec | null
      suggestions: string[]
      enhance: Enhance | null
    }
  }
}
