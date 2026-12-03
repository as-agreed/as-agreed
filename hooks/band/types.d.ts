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
  // 0.3.3 (ASAG-303): no record in the project folder; the band draws only that As-Agreed is on, its mode and the next step
  idle?: boolean
  // ASAG-326: the plugin's version on the idle line, from .claude-plugin/plugin.json
  version?: string
  // ASAG-326: none, received, drafted or recorded (`as-agreed mode --stage`), for the idle line's words
  stage?: string
  // ASAG-310: terms a brief passed on as agreed, apart from kept; `no result yet N` while their results have not arrived
  passed_on?: number
  no_result?: number
  labels_passed?: string[]
}

declare module 'claude-code' {
  interface PluginState {
    'as-agreed': { band: Band | null }
  }
}
