/** Not yet reviewed, confirmed, or rejected by the person. */
export type Verdict = 'pending' | 'right' | 'wrong'

export type Assumption = {
  /** A1, A2, ... in the order Claude recorded them. */
  id: string
  /** The assumption itself, one sentence. */
  text: string
  /** What it rests on or what it affects; empty when Claude gave none. */
  basis: string
  /** When Claude recorded it, ms since the epoch. */
  at: number
  verdict: Verdict
  /** The person's correction, saved with Enter; empty when none. */
  correction: string
  /** True once the verdict went out to Claude. */
  isSent: boolean
}

declare module 'claude-code' {
  interface PluginState {
    assumptions: { list: Assumption[] }
  }
}
