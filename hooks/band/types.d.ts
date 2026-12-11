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
  // ASAG-326: the plugin's version on the idle line, from .claude-plugin/plugin.json; ASAG-368: on the active band
  // too, from band.json (`src/as_agreed/version.py`), and the update-hint line under the band when a newer published
  // version is known (its fixes come from the update cache, never invented here)
  version?: string
  update?: string
  // ASAG-423 item 1 (V3): the align line — a second copy at another version is named, never silent
  align?: string
  // ASAG-423 fix run 2, item 5 (slice item 8): the newest closed run, when this session has no band file yet
  last_run?: { run: string; labels: string[]; why: string; folder: string }
  // ASAG-326: none, received, drafted or recorded (`as-agreed mode --stage`), for the idle line's words
  stage?: string
  // ASAG-310: terms a brief passed on as agreed, apart from kept; `no result yet N` while their results have not arrived
  passed_on?: number
  no_result?: number
  labels_passed?: string[]
  // 0.4.1 (ASAG-443 item 8, ASAG-446): terms not yet due, behind the "not due yet N" label
  not_due?: number
}

declare module 'claude-code' {
  interface PluginState {
    'as-agreed': { band: Band | null }
  }
}
