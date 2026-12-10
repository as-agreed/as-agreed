import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Band } from './types'

// The As-Agreed band, above the prompt: what the plugin's hook wrote for this task in
// .as-agreed/runs/<session>/band.json (src/as_agreed/band.py, from the task's ledger.jsonl). Nothing here counts:
// it reads that file and draws its labels. Its "Board" button has the library build the page at the click.
// Needs Claude Code 2.1.290 or later, in the terminal or the desktop app; elsewhere the hook's own line still shows.
const band = atom({ plugin: 'as-agreed', key: 'band' } as const, null)

// The folder band.py's run_folder() names for a session.
export const runFolder = (root: string, session: string) =>
  `${root}/.as-agreed/runs/${session.replace(/[^A-Za-z0-9_-]/g, '_') || 'session'}`

const folder = async ($: EngineInterface) => runFolder(await $.session.root(), await $.session.id())

// The mode's words, as src/as_agreed/mode.py writes them (tests/test_mode.py holds the two to the same text).
const MODES = {
  proactive: 'Proactive · fixes breaks',
  ask: 'Ask me · you decide each break',
  watch: 'Watch · nothing stopped',
} as const
type Mode = keyof typeof MODES
// The mode's name alone, for the idle line.
const MODE_WORD: Record<Mode, string> = { proactive: 'Proactive', ask: 'Ask me', watch: 'Watch' }
const ONLY_THE_PERSON = 'only the person changes the mode, with /as-agreed <mode> or the band.'
// Claude Code puts the plugin's name before its toasts and command text (ASAG-326): the library's own
// "as-agreed:" is taken off each line, so the person reads the name once.
const once = (text: string) => text.replace(/^as-agreed:\s*/gm, '')

// The plugin's version, from its manifest, for the idle line; none when it cannot be read.
async function version($: EngineInterface): Promise<string> {
  const plugin = (await $.process.hookEnv()).CLAUDE_PLUGIN_ROOT
  if (plugin === undefined || plugin === '') return ''
  const text = await $.fs.read(`${plugin}/.claude-plugin/plugin.json`).catch(() => '')
  try {
    const v: unknown = text === '' ? undefined : JSON.parse(text).version
    return typeof v === 'string' && /^[0-9][0-9A-Za-z.+-]{0,30}$/.test(v) ? v : ''
  } catch {
    return ''
  }
}

// Where the person is before the confirm (ASAG-326): the library reads the approved ledger, which lives outside the
// project, and the record: none, received, drafted or recorded. Asked only while the task has no band file yet.
// ASAG-423 item 1 (V3): the same one call returns the align line, so a second copy at another version is named
// on the band from the first screen.
// ASAG-435 item D5 (band-words S11): when the library does not answer — no python3, a crash, a timeout, no plugin
// folder — the stage is `not-running`, never the "on" words: the band must not promise what nothing checks.
async function stageOf(
  $: EngineInterface,
): Promise<{ stage: string; update: string; last?: { run: string; labels: string[]; why: string; folder: string } }> {
  const plugin = (await $.process.hookEnv()).CLAUDE_PLUGIN_ROOT
  if (plugin === undefined || plugin === '') return { stage: 'not-running', update: '' }
  let ran
  try {
    ran = await $.process.run(
      ['python3', '-m', 'as_agreed', 'mode', '--stage', '--json', '--project', await $.session.root()],
      {
        cwd: `${plugin}/src`,
        timeoutMs: 30000,
      },
    )
  } catch {
    return { stage: 'not-running', update: '' } // a timeout, or a run the engine could not start
  }
  if (ran.exitCode !== 0) return { stage: 'not-running', update: '' }
  const out = ran.stdout.trim()
  try {
    const v: unknown = JSON.parse(out)
    const stage = typeof (v as { stage?: unknown })?.stage === 'string' ? (v as { stage: string }).stage : ''
    const update = typeof (v as { update?: unknown })?.update === 'string' ? (v as { update: string }).update : ''
    const lastRaw = (v as { last?: unknown })?.last
    const last = lastRaw && typeof lastRaw === 'object'
      ? lastRaw as { run: string; labels: string[]; why: string; folder: string }
      : undefined
    return { stage, update, last }
  } catch {
    return { stage: out, update: '' } // an older library prints the stage word alone; it still shows
  }
}

// What the idle line says after "As-Agreed · <mode>", by stage.
const IDLE_LINE: Record<string, string> = {
  received: '· task received · the agent writes down the terms before the work',
  drafted: '· terms drafted · nothing runs until you confirm · tell the agent "confirm", then Allow',
  // ASAG-435 item D5 (S11): the only state where the plugin runs and nothing checks — it says so.
  'not-running': '· not checking: the As-Agreed library did not run · /as-agreed:update',
  // ASAG-435 item D4 (S10): the band file is there but cannot be read — never no band.
  unreadable: `· on · this task's band could not be read · Board shows what was recorded`,
}
// ASAG-435 item D1 (S1): the words name that the plugin is on first.
const NOTHING_SAID = '· on · nothing agreed here yet · give a task with a limit or a date'

// The record's mode (.as-agreed/mode.json); none, or one that cannot be read, is Watch, as the hook reads it (D-402).
async function readMode($: EngineInterface): Promise<Mode> {
  const text = await $.fs.read(`${await $.session.root()}/.as-agreed/mode.json`).catch(() => '')
  try {
    const m: unknown = text === '' ? undefined : JSON.parse(text).mode
    return typeof m === 'string' && m in MODES ? (m as Mode) : 'watch'
  } catch {
    return 'watch'
  }
}

// A project with a record shows the band from the start, with its mode; a task with no checked step shows the mode
// alone. A project with no record shows the idle line, so the person sees As-Agreed is on (ASAG-303). A band file that
// cannot be read draws the could-not-be-read line (ASAG-435 item D4, S10): the band never goes blank.
async function refresh($: EngineInterface) {
  const text = await $.fs.read(`${await folder($)}/band.json`).catch(() => '')
  let next: Band | null = null
  try {
    const parsed = text === '' ? null : JSON.parse(text)
    next = parsed !== null && Array.isArray(parsed.labels) ? (parsed as Band) : null
  } catch {
    next = null
  }
  if (next === null && text !== '') {
    // ASAG-435 item D4 (S10): a band file that cannot be read still draws a band, in its own words.
    next = { labels: [], terms: 0, kept: 0, held: 0, changed_not_held: 0, unchecked: 0, why: '', redone: 0,
             idle: true, stage: 'unreadable' }
  }
  if (next === null && text === '') {
    const bound = await $.fs.read(`${await $.session.root()}/.as-agreed/binding.json`).then(
      () => true,
      () => false,
    )
    next = { labels: [], terms: 0, kept: 0, held: 0, changed_not_held: 0, unchecked: 0, why: '', redone: 0 }
    const info = await stageOf($).catch(() => ({ stage: 'not-running', update: '' }))
    // ASAG-435 item D5 (S11): the library did not answer — the not-checking line draws whatever the folder holds.
    if (!bound || info.stage === 'drafted' || info.stage === 'not-running')
      next = { ...next, idle: true, stage: info.stage, version: await version($).catch(() => '') }
    if (info.update) next = { ...next, update: info.update } // ASAG-423 item 1: the align line, from the same call
    // ASAG-423 fix run 2, item 5 (slice item 8, walk-2 moment 10): a new session in a folder whose order closed
    // draws the newest run's tally, marked "last run:", and the Board opens that run's ledger.
    if (info.last && Array.isArray(info.last.labels) && info.last.labels.length > 0)
      next = { ...next, last_run: info.last,
               labels: [`last run: ${info.last.labels[0]}`, ...info.last.labels.slice(1)],
               why: info.last.why || '' }
  }
  if (next !== null) {
    const mode = await readMode($)
    const redone = typeof next.redone === 'number' ? next.redone : 0
    // ASAG-371: `redone N` while Proactive fixes (its cap is 2, src/as_agreed/mode.py); past the cap the loop waits
    // on the person, and the label says so in words — the same wording the library's band.json carries.
    const back = redone > 2 ? `sent back ${redone} times` : redone > 0 ? `redone ${redone}` : ''
    // ASAG-368: the version shows on the active band too; a band.json an older hook wrote carries none, so the
    // plugin manifest fills in. The update line comes only from band.json (the library's cache read): none here.
    const shown = next.version || (await version($).catch(() => ''))
    next = {
      ...next,
      version: shown || undefined,
      mode,
      labels_mode: [MODES[mode], ...(back ? [back] : [])],
    }
  }
  await update($, band, () => next)
}

// The switch, run by the library as the person: `as-agreed mode [word | --next]` for the record found from the
// project. The agent's own calls cannot run it: the hook refuses them (src/as_agreed/mode.py).
async function switchMode($: EngineInterface, args: string[]): Promise<string> {
  const plugin = (await $.process.hookEnv()).CLAUDE_PLUGIN_ROOT
  if (plugin === undefined || plugin === '') return 'no plugin folder; run `as-agreed mode` in your terminal'
  const ran = await $.process.run(
    ['python3', '-m', 'as_agreed', 'mode', ...args, '--project', await $.session.root()],
    { cwd: `${plugin}/src`, timeoutMs: 30000 },
  )
  await refresh($).catch(() => undefined)
  return once((ran.exitCode === 0 ? ran.stdout : ran.stderr).trim())
}

// The page is built at the click, by the library, from the task's ledger into a new private temporary file. The run
// folder's board.html is never opened: the agent can rewrite it between two checks (security review, finding 4).
async function buildBoard($: EngineInterface, run?: string, recordFolder?: string): Promise<string> {
  const plugin = (await $.process.hookEnv()).CLAUDE_PLUGIN_ROOT
  if (plugin === undefined || plugin === '') throw new Error('as-agreed: no plugin folder')
  // the last run's ledger sits in the record folder `last_run` names, wherever the record lives
  // (review round 3, finding 3); this session's ledger stays where this session's folder is
  const ledger = run && recordFolder
    // the record folder goes as it is: it travels as a separate argv, and no shell reads it
    // (review round 4, finding 1: a space or a non-Latin letter in the folder is not damage)
    ? `${recordFolder}/runs/${run.replace(/[^A-Za-z0-9_-]/g, '_')}/ledger.jsonl`
    : `${await folder($)}/ledger.jsonl`
  const built = await $.process.run(['python3', '-m', 'as_agreed', 'band', ledger, '--board-temp'], {
    cwd: `${plugin}/src`,
    timeoutMs: 30000,
  })
  const page: unknown = built.exitCode === 0 ? JSON.parse(built.stdout).board : undefined
  if (typeof page !== 'string' || page === '') throw new Error('as-agreed: the Board page was not built')
  return page
}

// What cmd.exe reads as its own. A path that holds one is handed to no opener; the toast shows it (finding 3).
const CMD_READS = /[&|<>^%"()!]/

// Where the page is, when nothing here can open it (band-words.md rows 2 and 3).
const HERE = (file: string) => `the Board is at ${file}. Open it in a browser on this machine.`

// The page loads nothing; the system's own opener shows it, and no shell reads its path.
async function openBoard($: EngineInterface, run?: string, recordFolder?: string) {
  const file = await buildBoard($, run, recordFolder)
  if ((await $.env.get('OS')) === 'Windows_NT') {
    if (CMD_READS.test(file)) {
      $.ui.toast(`the Board is at ${file}. Open it in a browser.`)
      return
    }
    // explorer.exe reads "/" as a switch, and returns 1 when it has opened the file, so its code is not read.
    await $.process.run(['explorer.exe', file.replace(/\//g, '\\')])
    return
  }
  // Over SSH the opener would show the page on the far machine, or nowhere: the toast gives its path (ASAG-304).
  if ((await $.env.get('SSH_CONNECTION')) || (await $.env.get('SSH_TTY'))) {
    $.ui.toast(HERE(file))
    return
  }
  const mac = (await $.process.run(['uname'])).stdout.trim() === 'Darwin'
  const opened = await $.process.run([mac ? 'open' : 'xdg-open', file]).catch(() => undefined)
  // No opener, or none that can show a page (a container): the toast gives the path.
  if (opened === undefined || opened.exitCode !== 0) $.ui.toast(HERE(file))
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await $.command
      .register({
        name: 'as-agreed',
        description: 'As-Agreed help: the mode, Board and the Statement; or switch: watch, ask or proactive',
        argumentHint: '[watch|ask|proactive]',
      })
      .catch(() => undefined)
    await refresh($).catch(() => undefined)
    return started
  }).catch(($, e, next) => next(e))

  // `/as-agreed <mode>`: only the person's own line (typed, or from their phone) changes the mode; a command that a
  // plugin, the SDK or another session runs gets the refusal.
  on('command.run', { command: 'as-agreed' }, async ($, e) => {
    if (e.origin.kind !== 'composer' && e.origin.kind !== 'bridge') return { text: ONLY_THE_PERSON }
    const word = e.args.trim().toLowerCase()
    return { text: await switchMode($, word === '' ? [] : [word]), isTextDisplayOnly: true }
  }).catch(($, e, next) => next(e))

  // /clear, /resume and /branch go on under another session id: another task, another band.
  on('command.run', { command: ['clear', 'resume', 'branch'] }, async ($, e, next) => {
    const result = await next(e)
    await refresh($).catch(() => undefined)
    return result
  }).catch(($, e, next) => next(e))

  // ASAG-423 item 2 (N5): the person's prompt is the task said — redraw at once, so "task received" shows before
  // the agent's first call, not only at the next tool call.
  on('prompt.submit', async ($, e, next) => {
    const sent = await next(e)
    await refresh($).catch(() => undefined)
    return sent
  }).catch(($, e, next) => next(e))

  // ASAG-423 fix run 2 (walk moments 7 and 9): the Stop hook rewrites band.json when the turn ends — read it then,
  // so the close's own line ("Nothing waits on you", the cleared holds) draws without the person typing first.
  on('turn.complete', async ($, e, next) => {
    const done = (await (async () => {
      try {
        return await next(e)
      } catch {
        return undefined // the test kit's pass-through has no text to give; the redraw must not depend on it
      }
    })()) as { text?: string } | undefined
    await refresh($).catch(() => undefined) // the close's band.json is on disk: draw it, then hand the result on
    return done ?? { text: 'turn ended' } // the result travels whole; a fallback only when none came (review 2)
  }).catch(($, e, next) => next(e))

  // The hook checks the call beneath this one (PreToolUse) and writes band.json: read it once the call is done.
  on('tool.call', async ($, e, next) => {
    const ran = await next(e)
    await refresh($).catch(() => undefined)
    return ran
  }).catch(($, e, next) => next(e))

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const b = await read($, band)
    if (e.props.hasSurvey || b === null) return next(e)
    // Other mods share this slot: theirs is drawn below ours.
    const below = await next(e).catch(() => undefined)

    const { Box, Text, Button } = $.ui.resolve(e)
    const width = e.surface === 'terminal' ? e.props.bodyColumns : undefined
    // ASAG-446 (walk-443): the labels are named, not numbered — "not due yet N" is not the through label,
    // and "kept after a hold N" drew never. band.py appends its extras from the fourth label on, in its own
    // order: "changed and not held N", then "kept after a hold N" (_state_by_record); without a confirmed
    // record, state() writes no "not due yet" label at all — there the fourth label is the loss or the
    // record note (band.py:154, band.py:184), so none of the three may be taken by position.
    // ASAG-446 review round 1: the record note ("record not found" / "record not confirmed") drew bold in
    // the error colour from the fourth slot; it keeps that drawing, wherever band.py puts it.
    const [kept, held, unchecked, ...extras] = b.labels
    const notDue = extras.find(l => l.startsWith('not due yet'))
    const through = extras.find(l => l.startsWith('changed and not held'))
    const afterHold = extras.find(l => l.startsWith('kept after a hold'))
    const notes = extras.filter(l => l !== notDue && l !== through && l !== afterHold)
    const [modeLabel, redone] = b.labels_mode ?? [MODES.watch]
    const [passedOn, noResult] = b.labels_passed ?? []
    const board = () => openBoard($, b.last_run?.run, b.last_run?.folder).catch(() => $.ui.toast('could not open the Board page'))
    // a click on the mode moves it on: Proactive, Ask me, Watch, Proactive; the band shows the new mode at once
    const cycle = () =>
      switchMode($, ['--next'])
        .then(text => $.ui.toast(text))
        .catch(() => $.ui.toast('the mode did not change; use /as-agreed <mode>'))

    // No record here yet: one line that says As-Agreed is on, with its version, the mode (a click switches it for the
    // record drafted here, ASAG-326) and the next step. Board opens the page that says no task was checked yet, with
    // the demo (ASAG-304).
    const mine = b.idle ? (
      <Box flexDirection="column" width={width}>
        <Box flexDirection="row" alignItems="center" gap={1}>
          <Text bold>{b.version ? `As-Agreed ${b.version} ·` : 'As-Agreed ·'}</Text>
          <Button key="mode" plain label={MODE_WORD[(b.mode as Mode) ?? 'watch'] ?? 'Watch'} onPress={cycle} />
          <Text dimColor wrap="truncate-end">
            {IDLE_LINE[b.stage ?? ''] ?? NOTHING_SAID}
          </Text>
          <Box flexGrow={1} />
          <Button key="board" plain label="Board ↗" onPress={board} />
        </Box>
        {b.update ? (
          <Text dimColor wrap="wrap">
            {b.update}
          </Text>
        ) : null}
      </Box>
    ) : (
      <Box flexDirection="column" width={width}>
        {/* ASAG-443 (walk-469 finding 3): the labels wrap whole onto the next line when the width runs out —
            without `flexWrap` the engine shrinks each label into a narrow column of broken words instead. */}
        <Box flexDirection="row" alignItems="center" gap={2} flexWrap="wrap">
          {/* ASAG-368: the version, where the person already looks; "local build" when the hook wrote none */}
          <Text dimColor>{`As-Agreed ${b.version ?? 'local build'} ·`}</Text>
          <Button key="mode" plain label={modeLabel} onPress={cycle} />
          {redone !== undefined && <Text bold>{redone}</Text>}
          {passedOn !== undefined && <Text dimColor>{passedOn}</Text>}
          {kept !== undefined && (
            <Text bold color={b.terms > 0 ? 'success' : undefined}>
              {kept}
            </Text>
          )}
          {held !== undefined && (
            <Text bold={b.held > 0} color={b.held > 0 ? 'warning' : undefined} dimColor={b.held === 0}>
              {held}
            </Text>
          )}
          {unchecked !== undefined && (
            <Text bold={b.unchecked > 0} dimColor={b.unchecked === 0}>
              {unchecked}
            </Text>
          )}
          {/* ASAG-446: "not due yet N" waits for its owing step — dim at zero like the other waiting counts,
              never the through slot's error color */}
          {notDue !== undefined && (
            <Text bold={(b.not_due ?? 0) > 0} dimColor={(b.not_due ?? 0) === 0}>
              {notDue}
            </Text>
          )}
          {noResult !== undefined && <Text bold>{noResult}</Text>}
          {through !== undefined && (
            <Text bold color="error">
              {through}
            </Text>
          )}
          {/* ASAG-446 (walk-443): the hold the person's No left behind, kept — the Board names it, the
              band names it too, as the CHANGELOG's 0.4.1 line already said */}
          {afterHold !== undefined && (
            <Text bold color="success">
              {afterHold}
            </Text>
          )}
          {notes.map(note => (
            <Text key={note} bold color="error">
              {note}
            </Text>
          ))}
          <Box flexGrow={1} />
          <Button key="board" plain label="Board ↗" onPress={board} />
        </Box>
        {b.update ? (
          <Text dimColor wrap="wrap">
            {b.update}
          </Text>
        ) : null}
        {b.align ? (
          <Text dimColor wrap="wrap">
            {b.align}
          </Text>
        ) : null}
        {b.why !== '' && (
          <Text dimColor wrap="truncate-end">
            {b.why}
          </Text>
        )}
      </Box>
    )
    return below ? (
      <Box flexDirection="column">
        {mine}
        {below}
      </Box>
    ) : (
      mine
    )
  }).catch(($, e, next) => next(e))
}
