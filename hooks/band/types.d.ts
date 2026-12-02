// What src/as_agreed/band.py writes to .as-agreed/runs/<session>/band.json, and the band module reads.
export type Band = {
  labels: string[]
  terms: number
  kept: number
  held: number
  changed_not_held: number
  unchecked: number
  why: string
  // 0.3.1: the mode in text, and `redone N` when Proactive sent the agent back (src/as_agreed/mode.py)
  mode?: string
  labels_mode?: string[]
  redone?: number
}

declare module 'claude-code' {
  interface PluginState {
    'as-agreed': { band: Band | null }
  }
}
