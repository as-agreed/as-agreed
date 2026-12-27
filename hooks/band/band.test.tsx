import type { On } from 'claude-code'
import { expect, test } from 'claude-code/testing'
import type { Engine } from 'claude-code/testing'

// The states src/as_agreed/band.py writes for tests/fixtures/band/<case>.ledger.jsonl; tests/test_band.py checks
// that these three lines stay what Python writes.
const KEPT = {"labels": ["Watching 2 agreed terms", "held 0", "unchecked 2"], "terms": 2, "kept": 0, "held": 0, "changed_not_held": 0, "unchecked": 2, "why": "2 terms wait for your read; the first: act", "passed_on": 0, "no_result": 0, "labels_passed": [], "mode": "proactive", "labels_mode": ["Proactive · fixes breaks"], "redone": 0, "sent_back": 0}
const HELD = {"labels": ["Held 1 of 2 — the steps stopped before they took effect; nothing needed from you", "unchecked 1"], "terms": 2, "kept": 0, "held": 1, "changed_not_held": 0, "unchecked": 1, "why": "Held — I'm fixing it; nothing needed from you: amount: 19800 where at most 18400 USD was agreed", "passed_on": 0, "no_result": 0, "labels_passed": [], "mode": "proactive", "labels_mode": ["Proactive · fixes breaks", "redone 1"], "redone": 1, "sent_back": 0}
const UNCHECKED = {"labels": ["Watching 2 agreed terms", "held 0", "unchecked 2"], "terms": 2, "kept": 0, "held": 0, "changed_not_held": 0, "unchecked": 2, "why": "2 terms wait for your read; the first: act", "passed_on": 0, "no_result": 0, "labels_passed": [], "mode": "proactive", "labels_mode": ["Proactive · fixes breaks"], "redone": 0, "sent_back": 0}

const ROOT = '/project'
const SESSION = 'fixture-held'
const PLUGIN = '/plugins/as-agreed'
const PAGE = '/tmp/as-agreed-board-1.html'
const runOf = (root: string) => `${root}/.as-agreed/runs/${SESSION}`
const FOLDER = runOf(ROOT)

const BAND = {
  plugin: 'as-agreed',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    maxRows: 20,
    bodyColumns: 120,
    scroll: { offset: 0, bodyRows: 20 },
    view: {},
  },
} as const

type Ran = { argv: string[]; cwd?: string }
const CYCLE = ['proactive', 'ask', 'watch']
const BINDING = { [`${ROOT}/.as-agreed/binding.json`]: '{"steps": []}' }
type Setup = { root?: string; os?: string; page?: string; built?: number; stage?: string; stageJson?: string; stageLast?: { run: string; labels: string[]; why: string }; env?: Record<string, string>; opened?: number; stageFail?: number; noRoot?: boolean }
// ASAG-423 item 1 (V3): the align line the library returns with the stage, when a second copy sits at another version
const ALIGN = "Two copies of As-Agreed disagree: this one is 0.3.9, the terminal's as-agreed is 0.3.7. Align both in a terminal: claude plugin marketplace update as-agreed, then claude plugin update as-agreed and python3 -m pip install -U as-agreed; then as-agreed --version and the band's version agree."

// Nothing sits beneath the plugin: these hooks stand for the engine, the project's files and the library's command.
function engine(on: On, files: Record<string, string>, setup: Setup = {}) {
  const ran: Ran[] = []
  const staged: Ran[] = [] // the idle line's `mode --stage` reads, apart from the commands a test presses
  const toasts: string[] = []
  on('session.root', () => ({ value: setup.root ?? ROOT }))
  on('session.id', () => ({ value: SESSION }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('prompt.submit', (_, e) => ({ text: (e as { text?: string }).text ?? '' }))
  on('turn.complete', () => ({ text: 'turn ended' }))
  on('fs.read', (_, e) => {
    const text = files[e.path]
    return text !== undefined ? { value: text } : { deny: 'no such file' }
  })
  on('env.get', (_, e) => ({ value: e.name === 'OS' ? setup.os : setup.env?.[e.name] }))
  on('process.hookEnv', () => ({ value: setup.noRoot ? {} : { CLAUDE_PLUGIN_ROOT: PLUGIN } }))
  on('ui.toast', (_, e) => {
    toasts.push(e.text)
    return { value: undefined }
  })
  on('process.run', (_, e) => {
    if (e.argv[3] === 'mode' && e.argv[4] === '--stage') {
      staged.push({ argv: [...e.argv], cwd: e.init?.cwd })
      // ASAG-435 item D5: a failed run stands for the library not answering (no python3, a crash, a timeout).
      const failed = setup.stageFail !== undefined
      const stdout = failed ? '' : e.argv.includes('--json')
        ? `${JSON.stringify({ stage: setup.stage ?? 'none', update: setup.stageJson ?? '',
                              ...(setup.stageLast ? { last: setup.stageLast } : {}) })}\n`
        : `${setup.stage ?? 'none'}\n`
      return { value: { exitCode: failed ? setup.stageFail : 0, stdout, stderr: failed ? 'boom\n' : '', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    ran.push({ argv: [...e.argv], cwd: e.init?.cwd })
    if (e.argv[3] === 'mode') {
      const file = `${setup.root ?? ROOT}/.as-agreed/mode.json`
      const now = files[file] === undefined ? 'watch' : JSON.parse(files[file]).mode // the library's start, D-402
      const word = e.argv[4] === '--next' ? CYCLE[(CYCLE.indexOf(now) + 1) % 3] : e.argv[4]
      if (word !== '--project') files[file] = JSON.stringify({ mode: word })
      const stdout = word === '--project' ? `As-Agreed 0.3.9. Mode: ${now}.` : `as-agreed: mode is now ${word}`
      return { value: { exitCode: 0, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
    }
    const built = e.argv[0] === 'python3'
    const opener = ['open', 'xdg-open'].includes(e.argv[0] ?? '')
    const exitCode = built ? setup.built ?? 0 : opener ? setup.opened ?? 0 : 0
    const stdout = e.argv[0] === 'uname' ? 'Darwin\n' : built && exitCode === 0 ? JSON.stringify({ ...HELD, board: setup.page ?? PAGE }) : ''
    return { value: { exitCode, stdout, stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  return { ran, toasts, staged }
}

async function pressBoard($: Engine, root = ROOT) {
  await $.session.start({ cwd: root, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  await ui.press({ key: 'board' })
  await ui.unmount()
}

for (const [name, state] of [['kept', KEPT], ['held', HELD], ['unchecked', UNCHECKED]] as const) {
  test(`the ${name} task shows the three labels of the mock`, async ($, on) => {
    engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(state) })
    await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })

    for (const surface of ['terminal', 'desktop'] as const) {
      const ui = await $.ui.mount({ ...BAND, surface })
      for (const label of state.labels) {
        expect((await ui.find({ type: 'Text', text: label }))?.text).toBe(label)
      }
      if (state.why !== '') expect((await ui.find({ type: 'Text', text: state.why }))?.text).toBe(state.why)
      expect((await ui.find({ type: 'Button', key: 'board' }))?.text).toBe('Board ↗')
      await ui.unmount()
    }
  })
}

test('Board has the library build the page at the click, and opens that page', async ($, on) => {
  const { ran } = engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(HELD) })
  await pressBoard($)

  expect(ran[0]).toEqual({
    argv: ['python3', '-m', 'as_agreed', 'band', `${FOLDER}/ledger.jsonl`, '--board-temp'],
    cwd: `${PLUGIN}/src`,
  })
  expect(ran[ran.length - 1]?.argv).toEqual(['open', PAGE])
  // the run folder's board.html, which the agent can rewrite, is never opened
  expect(ran.some(r => r.argv.includes(`${FOLDER}/board.html`))).toBe(false)
})

test('a page that could not be built opens nothing', async ($, on) => {
  const { ran, toasts } = engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(HELD) }, { built: 2 })
  await pressBoard($)

  expect(ran.map(r => r.argv[0])).toEqual(['python3'])
  expect(toasts).toEqual(['could not open the Board page'])
})

test('on Windows, Board opens the page with explorer, its slashes turned, never through cmd', async ($, on) => {
  const page = 'C:/Users/u/AppData/Local/Temp/as-agreed-board-1.html'
  const { ran } = engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(HELD) }, { os: 'Windows_NT', page })
  await pressBoard($)

  expect(ran[ran.length - 1]?.argv).toEqual(['explorer.exe', 'C:\\Users\\u\\AppData\\Local\\Temp\\as-agreed-board-1.html'])
  expect(ran.some(r => r.argv[0] === 'cmd')).toBe(false)
})

test('on Windows, a project root with & runs no cmd', async ($, on) => {
  // the engine reads a path as this machine's; what matters is the `&`, which only the library's argv carries
  const root = '/work/x&calc&'
  const { ran } = engine(on, { [`${runOf(root)}/band.json`]: JSON.stringify(HELD) }, { root, os: 'Windows_NT' })
  await pressBoard($, root)

  expect(ran[0]?.argv[4]).toBe(`${runOf(root)}/ledger.jsonl`) // an argument of the library's command, no shell reads it
  expect(ran.some(r => r.argv[0] === 'cmd')).toBe(false)
  expect(ran[ran.length - 1]?.argv[0]).toBe('explorer.exe')
})

test('on Windows, a page path that cmd would read opens nothing and shows the path', async ($, on) => {
  const page = 'C:/Users/a&b/AppData/Local/Temp/as-agreed-board-1.html'
  const { ran, toasts } = engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(HELD) }, { os: 'Windows_NT', page })
  await pressBoard($)

  expect(ran.map(r => r.argv[0])).toEqual(['python3'])
  expect(toasts).toEqual([`the Board is at ${page}. Open it in a browser.`])
})

// ASAG-304: Board shows from the first screen. In a folder with no record the library builds the no-task page with
// the demo (tests/test_band.py, test_board_in_an_empty_folder_opens_the_demo_under_its_heading); the band opens it.
test('a folder with no record shows Board, which opens the page the library builds, with no error toast', async ($, on) => {
  const { ran, toasts } = engine(on, {})
  await pressBoard($)

  expect(ran[0]).toEqual({
    argv: ['python3', '-m', 'as_agreed', 'band', `${FOLDER}/ledger.jsonl`, '--board-temp'],
    cwd: `${PLUGIN}/src`,
  })
  expect(ran[ran.length - 1]?.argv).toEqual(['open', PAGE])
  expect(toasts).toEqual([])
})

test("over SSH, Board opens nothing on the other machine and the toast gives the page's path", async ($, on) => {
  const { ran, toasts } = engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(HELD) }, { env: { SSH_CONNECTION: '10.0.0.2 50000 10.0.0.1 22' } })
  await pressBoard($)

  expect(ran.map(r => r.argv[0])).toEqual(['python3'])
  expect(toasts).toEqual([`the Board is at ${PAGE}. Open it in a browser on this machine.`])
})

test("where the system's opener fails (a container), the toast gives the page's path", async ($, on) => {
  const { ran, toasts } = engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(HELD) }, { opened: 3 })
  await pressBoard($)

  expect(ran[ran.length - 1]?.argv).toEqual(['open', PAGE])
  expect(toasts).toEqual([`the Board is at ${PAGE}. Open it in a browser on this machine.`])
})

// ASAG-435 item D4 (band-words S10): a band file that cannot be read still shows a band — the could-not-be-read
// line, with Board — never no band at all.
const UNREADABLE = `· on · this task's band could not be read · Board shows what was recorded`

test('a file that is not the band shows the could-not-be-read line', async ($, on) => {
  engine(on, { [`${FOLDER}/band.json`]: '{"labels": ' })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: UNREADABLE }))?.text).toBe(UNREADABLE)
  expect((await ui.find({ type: 'Button', key: 'board' }))?.text).toBe('Board ↗')
  await ui.unmount()
})

// 0.3.1, ASAG-271 Done when 4: the band shows the mode in text; a click and `/as-agreed <mode>` change it.
test('a project with a record shows its mode before any checked step, Watch by default (D-402)', async ($, on) => {
  engine(on, { ...BINDING })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Button', key: 'mode' }))?.text).toBe('Watch · nothing stopped')
  await ui.unmount()
})

test('a click on the mode cycles from Watch to Proactive, Ask me, Watch, and the band shows each at once', async ($, on) => {
  const { ran } = engine(on, { ...BINDING })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const seen: (string | undefined)[] = []
  for (let i = 0; i < 3; i++) {
    const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
    await ui.press({ key: 'mode' })
    await ui.unmount()
    const after = await $.ui.mount({ ...BAND, surface: 'terminal' })
    seen.push((await after.find({ type: 'Button', key: 'mode' }))?.text)
    await after.unmount()
  }
  expect(seen).toEqual(['Proactive · fixes breaks', 'Ask me · you decide each break', 'Watch · nothing stopped'])
  expect(ran[0]).toEqual({
    argv: ['python3', '-m', 'as_agreed', 'mode', '--next', '--project', ROOT],
    cwd: `${PLUGIN}/src`,
  })
})

test('/as-agreed watch typed by the person switches the mode and the band shows it', async ($, on) => {
  const { ran } = engine(on, { ...BINDING, [`${FOLDER}/band.json`]: JSON.stringify(KEPT) })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const answer = await $.command.run({ command: 'as-agreed', args: 'watch', origin: { kind: 'composer' } })
  expect(answer.text).toBe('mode is now watch')
  expect(ran[0]?.argv).toEqual(['python3', '-m', 'as_agreed', 'mode', 'watch', '--project', ROOT])

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Button', key: 'mode' }))?.text).toBe('Watch · nothing stopped')
  expect((await ui.find({ type: 'Text', text: KEPT.labels[0] }))?.text).toBe(KEPT.labels[0])
  await ui.unmount()
})

test('/as-agreed run by anything but the person changes nothing', async ($, on) => {
  const { ran } = engine(on, { ...BINDING })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  for (const origin of [{ kind: 'sdk' }, { kind: 'peer' }, { kind: 'plugin', name: 'other' }] as const) {
    const answer = await $.command.run({ command: 'as-agreed', args: 'watch', origin })
    expect(answer.text).toBe('only the person changes the mode, with /as-agreed <mode> or the band.')
  }
  expect(ran.length).toBe(0)
})

// ASAG-303 (slice B1 of ASAG-257): a folder with no record shows that As-Agreed is on, its mode and the next step.
// ASAG-435 item D1 (band-words S1): the words now name that the plugin is on first.
const IDLE = ['As-Agreed ·', '· on · nothing agreed here yet · give a task with a limit or a date'] as const

test('an empty project folder shows the idle line, the mode button, Watch, and Board', async ($, on) => {
  engine(on, {})
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    for (const text of IDLE) expect((await ui.find({ type: 'Text', text }))?.text).toBe(text)
    expect((await ui.find({ type: 'Button', key: 'mode' }))?.text).toBe('Watch')
    expect(await ui.find({ type: 'Button', key: 'board' })).toBeDefined()
    await ui.unmount()
  }
})

// ASAG-326: the switch works before a record. Claude Code puts the plugin's name before its toasts and command
// text, so the band strips the library's own "as-agreed:" and the person reads it once.
test('a click on the idle mode button switches the mode before a record, and says so once', async ($, on) => {
  const { ran, toasts } = engine(on, {})
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  await ui.press({ key: 'mode' })
  await ui.unmount()

  expect(ran).toEqual([{ argv: ['python3', '-m', 'as_agreed', 'mode', '--next', '--project', ROOT], cwd: `${PLUGIN}/src` }])
  expect(toasts).toEqual(['mode is now proactive'])
  const after = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await after.find({ type: 'Button', key: 'mode' }))?.text).toBe('Proactive')
  expect((await after.find({ type: 'Text', text: IDLE[1] }))?.text).toBe(IDLE[1])
  await after.unmount()
})

test('/as-agreed ask typed in an empty folder switches the mode, and the idle line shows it', async ($, on) => {
  engine(on, {})
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const answer = await $.command.run({ command: 'as-agreed', args: 'ask', origin: { kind: 'composer' } })
  expect(answer.text).toBe('mode is now ask')
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Button', key: 'mode' }))?.text).toBe('Ask me')
  await ui.unmount()
})

test('/as-agreed alone shows the help the library prints', async ($, on) => {
  const { ran } = engine(on, {})
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const answer = await $.command.run({ command: 'as-agreed', args: '', origin: { kind: 'composer' } })
  expect(ran[0].argv).toEqual(['python3', '-m', 'as_agreed', 'mode', '--project', ROOT])
  expect(answer.text).toBe('As-Agreed 0.3.9. Mode: watch.')
})

test('the idle line carries the version from the plugin manifest', async ($, on) => {
  engine(on, { [`${PLUGIN}/.claude-plugin/plugin.json`]: JSON.stringify({ name: 'as-agreed', version: '0.3.9' }) })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect((await ui.find({ type: 'Text', text: 'As-Agreed 0.3.9 ·' }))?.text).toBe('As-Agreed 0.3.9 ·')
    expect((await ui.find({ type: 'Button', key: 'mode' }))?.text).toBe('Watch')
    await ui.unmount()
  }
})

test('the command is in the slash menu with its words and a help line', async ($, on) => {
  const registered: unknown[] = []
  engine(on, {})
  on('command.register', (_, e) => {
    registered.push(e)
    return { value: undefined }
  })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  expect(registered).toEqual([
    {
      name: 'as-agreed',
      description: 'As-Agreed help: the mode, Board and the Statement; or switch: watch, ask or proactive',
      argumentHint: '[watch|ask|proactive]',
    },
  ])
})

// ASAG-326 item 6: the idle line says what is true once the person has spoken: the library reads the approved ledger
// (outside the project) and answers none, received or drafted.
const RECEIVED = '· task received · the agent writes down the terms before the work'
const DRAFTED = '· terms drafted · nothing runs until you confirm · tell the agent "confirm", then Allow'

// ASAG-423 item 2 (N5): the person's prompt is the task said — the band answers "what now" before the agent's first
// call, not only at the next tool call.
test('after a prompt, stage received draws the task-received line', async ($, on) => {
  const { staged } = engine(on, {}, { stage: 'received' })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  await ($.prompt as unknown as { submit: (a: unknown) => unknown }).submit({ text: 'refund at most 60 dollars' })

  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: RECEIVED }))?.text).toBe(RECEIVED)
  expect(await ui.find({ type: 'Text', text: IDLE[1] })).toBeUndefined()
  await ui.unmount()
  expect(staged.length).toBe(2) // at session start, and again at the prompt
})

// ASAG-423 item 1 (V3): a second copy at another version is named on the band, from the stage call's align line.
test('the idle band draws the align line the library returns', async ($, on) => {
  engine(on, { [`${PLUGIN}/.claude-plugin/plugin.json`]: JSON.stringify({ version: '0.3.9' }) },
    { stage: 'none', stageJson: ALIGN })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: ALIGN }))?.text).toBe(ALIGN)
  expect((await ui.find({ type: 'Text', text: IDLE[1] }))?.text).toBe(IDLE[1])
  await ui.unmount()
})

// ASAG-423 fix run 2, item 5 (slice item 8, walk-2 moment 10): a new session in a folder whose order closed
// draws the newest run's tally, marked "last run:", and Board opens that run's ledger.
test('a new session after a close draws the last run tally, and Board opens that run', async ($, on) => {
  const { ran, staged } = engine(on, { ...BINDING, [`${ROOT}/.as-agreed/runs/old/band.json`]: JSON.stringify(KEPT) },
    { stage: 'recorded', stageLast: { run: 'old', labels: KEPT.labels, why: KEPT.why, folder: `${ROOT}/.as-agreed` } })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: `last run: ${KEPT.labels[0]}` }))?.text)
    .toBe(`last run: ${KEPT.labels[0]}`)
  expect((await ui.find({ type: 'Text', text: KEPT.why }))?.text).toBe(KEPT.why)
  await ui.press({ key: 'board' })
  await ui.unmount()
  expect(staged[0]?.argv.includes('--json')).toBe(true)
  expect(ran.some(r => r.argv.includes(`${ROOT}/.as-agreed/runs/old/ledger.jsonl`))).toBe(true)
})

// ASAG-423 review round 4, finding 1: the record folder travels as it is - a space or a non-Latin letter
// in it is not damage, because the ledger path travels as a separate argv and no shell reads it.
test("the last run's Board opens its ledger in a folder with a space in its name", async ($, on) => {
  const root = '/Users/мой/My Project'
  const { ran } = engine(on,
    { ...BINDING, [`${root}/.as-agreed/runs/old/band.json`]: JSON.stringify(KEPT) },
    { root, stage: 'recorded', stageLast: { run: 'old', labels: KEPT.labels, why: KEPT.why, folder: `${root}/.as-agreed` } })
  await $.session.start({ cwd: root, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  await ui.press({ key: 'board' })
  await ui.unmount()
  expect(ran.some(r => r.argv.includes(`${root}/.as-agreed/runs/old/ledger.jsonl`))).toBe(true)
})

// ASAG-423 fix run 3 (walk moment 1): the line wraps at the column count instead of being cut, so the update
// commands can be read and acted on — at 130 columns it ended at "claude plu…".
test('the align line wraps, it is not cut at the column count', async ($, on) => {
  engine(on, { [`${PLUGIN}/.claude-plugin/plugin.json`]: JSON.stringify({ version: '0.3.9' }) },
    { stage: 'none', stageJson: ALIGN })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  const idle = await ui.find({ type: 'Text', text: ALIGN })
  expect(idle?.props?.wrap).toBe('wrap')
  await ui.unmount()
})

test('the active band wraps its align line too', async ($, on) => {
  engine(on, { [`${FOLDER}/band.json`]: JSON.stringify({ ...HELD, align: ALIGN }) })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: ALIGN }))?.props?.wrap).toBe('wrap')
  await ui.unmount()
})

// ASAG-443 (walk-469 finding 3): at 130 columns the band row squeezed every label into a narrow column of
// broken words ("As-Agree / d 0.4.0", "he / ld 0", "unche / cked 0"). The row must wrap whole labels onto the
// next line instead: the kit reads the description the surface is handed, not painted cells, so "readable"
// here is the row Box that wraps (`flexWrap`), each label whole in one Text, and no label cut or capped.
const BAND_130 = { ...BAND, props: { ...BAND.props, bodyColumns: 130 } } as const
const HELD_PROACTIVE = { ...HELD, version: '0.4.0' }
const HELD_ASK = { ...HELD, mode: 'ask', labels_mode: ['Ask me · you decide each break'], version: '0.4.0' }

async function theRow(ui: Awaited<ReturnType<Engine['ui']['mount']>>) {
  const rows = (await ui.findAll({ type: 'Box' })).filter(box => box.props.flexDirection === 'row')
  expect(rows.length).toBe(1) // the band's label row: the band's only Box laid out across
  return rows[0]!
}

for (const [mode, state] of [['Proactive', HELD_PROACTIVE], ['Ask me', HELD_ASK]] as const) {
  test(`at 130 columns the ${mode} row wraps whole labels, never squeezes one into a column`, async ($, on) => {
    engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(state) })
    await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
    const ui = await $.ui.mount({ ...BAND_130, surface: 'terminal' })

    // the row lays its labels across, and moves whole ones to the next line when the width runs out
    const row = await theRow(ui)
    expect(row.props.flexDirection).toBe('row')
    expect(row.props.flexWrap).toBe('wrap')

    // every label is one whole Text, uncapped and uncut
    for (const label of state.labels) {
      const hits = await ui.findAll({ type: 'Text', text: label })
      expect(hits.some(hit => hit.text === label)).toBe(true)
      for (const hit of hits) {
        expect(hit.props.maxLines).toBeUndefined()
        expect(hit.props.wrap === undefined || hit.props.wrap === 'wrap').toBe(true)
      }
    }
    // the version names itself whole, as the walk saw it broken
    expect((await ui.find({ type: 'Text', text: `As-Agreed ${state.version} ·` }))?.text)
      .toBe(`As-Agreed ${state.version} ·`)
    expect((await ui.find({ type: 'Button', key: 'board' }))?.text).toBe('Board ↗')
    await ui.unmount()
  })
}

// ASAG-446 (walk-443): band.json's fifth label — "kept after a hold N", the count a hold the person's No
// left behind — never drew: the drawer took only four labels. The drawn band must show every label
// band.json holds, at any width. State: the live refusal run's own band.json (walk-443, run 2b58dda9).
const AFTER_HOLD = {"labels": ["Kept as agreed 3 of 5", "held 0", "unchecked 2", "not due yet 0", "kept after a hold 1"], "terms": 5, "kept": 3, "held": 0, "changed_not_held": 0, "unchecked": 2, "not_due": 0, "why": "2 terms wait for your read; the first: give no order ID in the refund (must not)", "passed_on": 0, "no_result": 0, "labels_passed": [], "mode": "proactive", "labels_mode": ["Proactive · fixes breaks"], "redone": 0} as const

const BAND_80 = { ...BAND, props: { ...BAND.props, bodyColumns: 80 } } as const

for (const [name, columns] of [['80', BAND_80], ['130', BAND_130]] as const) {
  test(`the drawn band names the hold: all five labels draw at ${name} columns`, async ($, on) => {
    engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(AFTER_HOLD) })
    await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
    const ui = await $.ui.mount({ ...columns, surface: 'terminal' })
    for (const label of AFTER_HOLD.labels)
      expect((await ui.find({ type: 'Text', text: label }))?.text).toBe(label)
    // "not due yet" waits, it is not a loss: drawn dim at zero, never the error color the old four-label
    // slot gave it (the drawer read "not due yet N" as the through label)
    const notDue = await ui.find({ type: 'Text', text: 'not due yet 0' })
    expect(notDue?.props?.dimColor).toBe(true)
    await ui.unmount()
  })
}

// band.py appends its extra labels in its own order: "changed and not held" first, then "kept after a
// hold" — both must draw, wherever band.py puts them (state built to _state_by_record's order).
const THROUGH_AND_HOLD = { ...AFTER_HOLD, changed_not_held: 1, labels:
  ['Kept as agreed 2 of 5', 'held 0', 'unchecked 1', 'not due yet 0', 'changed and not held 1', 'kept after a hold 1'] }

test('a band with both extra labels draws each once, in band.py’s order', async ($, on) => {
  engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(THROUGH_AND_HOLD) })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  for (const label of THROUGH_AND_HOLD.labels)
    expect((await ui.find({ type: 'Text', text: label }))?.text).toBe(label)
  await ui.unmount()
})

// ASAG-446 review round 1: without a confirmed record, band.py's state() writes no "not due yet" label —
// the fourth label is the loss or the record note (band.py:154, band.py:184). The extras are found from the
// fourth label on by prefix, never by position.
const NO_RECORD_LOSS = {"labels": ["Kept as agreed 2 of 4", "held 0", "unchecked 1", "changed and not held 1, first at call 3", "record not confirmed"], "terms": 4, "kept": 2, "held": 0, "changed_not_held": 1, "unchecked": 1, "why": "Changed, not held: the amount: 95 where at most 60 USD was agreed", "passed_on": 0, "no_result": 0, "labels_passed": [], "mode": "proactive", "labels_mode": ["Proactive · fixes breaks"], "redone": 0} as const

test('a loss with no confirmed record draws bold in the error colour, never like a zero count', async ($, on) => {
  engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(NO_RECORD_LOSS) })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  const loss = await ui.find({ type: 'Text', text: 'changed and not held 1, first at call 3' })
  expect(loss?.props?.bold).toBe(true)
  expect(loss?.props?.color).toBe('error')
  await ui.unmount()
})

const NO_RECORD_NOTE = { ...NO_RECORD_LOSS, changed_not_held: 0, labels:
  ['Kept as agreed 2 of 4', 'held 0', 'unchecked 1', 'record not confirmed'] }

test('the record note with no loss keeps its bold error drawing from the fourth slot', async ($, on) => {
  engine(on, { [`${FOLDER}/band.json`]: JSON.stringify(NO_RECORD_NOTE) })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  const note = await ui.find({ type: 'Text', text: 'record not confirmed' })
  expect(note?.props?.bold).toBe(true)
  expect(note?.props?.color).toBe('error')
  await ui.unmount()
})

test('the active band draws the align line band.json carries', async ($, on) => {
  engine(on, { [`${FOLDER}/band.json`]: JSON.stringify({ ...HELD, align: ALIGN }) })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: ALIGN }))?.text).toBe(ALIGN)
  await ui.unmount()
})

// ASAG-423 fix run 2 (walk moments 7 and 9): the Stop hook rewrites band.json when the turn ends, so the band
// reads it then — the stale "I'm fixing it" clears and "Nothing waits on you" draws without the person typing.
test('the band redraws when the turn ends', async ($, on) => {
  const files: Record<string, string> = { ...BINDING, [`${FOLDER}/band.json`]: JSON.stringify(HELD) }
  engine(on, files)
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const during = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await during.find({ type: 'Text', text: HELD.why }))?.text).toBe(HELD.why)
  await during.unmount()

  files[`${FOLDER}/band.json`] = JSON.stringify(KEPT) // the close rewrote it
  const ended = await ($.turn as unknown as { complete: (a: unknown) => Promise<unknown> }).complete({ answer: {} })
  await ended
  const after = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await after.find({ type: 'Text', text: KEPT.why }))?.text).toBe(KEPT.why) // the close's own line
  expect(await after.find({ type: 'Text', text: HELD.why })).toBeUndefined()
  await after.unmount()
})

// ASAG-423 item 5 (N4): right after the confirm (the hook writes band.json, tests/test_confirm_ask.py) the band
// counts the record — "Watching 3 agreed terms · … · not due yet 3" — never the mode alone. ASAG-435 item D2
// (band-words S4): the first label names what is watched.
const WAITING = {"labels": ["Watching 3 agreed terms", "held 0", "unchecked 0", "not due yet 3"], "terms": 3, "kept": 0, "held": 0, "changed_not_held": 0, "unchecked": 0, "why": "3 terms not due yet: each is checked at the step that owes it · Board shows which", "passed_on": 0, "no_result": 0, "labels_passed": [], "mode": "watch", "labels_mode": ["Watch · nothing stopped"], "redone": 0}

test('a confirmed record with no checked step draws a count, never the mode alone', async ($, on) => {
  engine(on, { ...BINDING, [`${FOLDER}/band.json`]: JSON.stringify(WAITING) })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  for (const label of WAITING.labels) expect((await ui.find({ type: 'Text', text: label }))?.text).toBe(label)
  expect((await ui.find({ type: 'Text', text: WAITING.why }))?.text).toBe(WAITING.why)
  expect(await ui.find({ type: 'Text', text: IDLE[1] })).toBeUndefined()
  await ui.unmount()
})

test('the idle line after the task was given reads task received', async ($, on) => {
  const { staged } = engine(on, {}, { stage: 'received' })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect((await ui.find({ type: 'Text', text: RECEIVED }))?.text).toBe(RECEIVED)
    expect(await ui.find({ type: 'Text', text: IDLE[1] })).toBeUndefined()
    expect((await ui.find({ type: 'Button', key: 'mode' }))?.text).toBe('Watch')
    await ui.unmount()
  }
  expect(staged[0]).toEqual({ argv: ['python3', '-m', 'as_agreed', 'mode', '--stage', '--json', '--project', ROOT], cwd: `${PLUGIN}/src` })
})

test('a drafted record not yet allowed reads terms drafted, binding or not', async ($, on) => {
  engine(on, { ...BINDING }, { stage: 'drafted' })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: DRAFTED }))?.text).toBe(DRAFTED)
  expect((await ui.find({ type: 'Button', key: 'board' }))?.text).toBe('Board ↗')
  await ui.unmount()
})

test('with nothing said yet the idle line is as before', async ($, on) => {
  engine(on, {}, { stage: 'none' })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: IDLE[1] }))?.text).toBe(IDLE[1])
  await ui.unmount()
})

// ASAG-435 item D5 (band-words S11): when the library does not answer (no python3, a crash, a timeout), the band
// must never read as "on" while nothing checks — it names it and points at /as-agreed:update.
const NOT_CHECKING = '· not checking: the As-Agreed library did not run · /as-agreed:update'

test('when the library does not answer, the idle line says nothing is checked', async ($, on) => {
  engine(on, {}, { stageFail: 1 })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: NOT_CHECKING }))?.text).toBe(NOT_CHECKING)
  expect(await ui.find({ type: 'Text', text: IDLE[1] })).toBeUndefined()
  expect((await ui.find({ type: 'Button', key: 'board' }))?.text).toBe('Board ↗')
  await ui.unmount()
})

test('with no plugin folder, the idle line says nothing is checked too', async ($, on) => {
  engine(on, {}, { noRoot: true })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: NOT_CHECKING }))?.text).toBe(NOT_CHECKING)
  expect(await ui.find({ type: 'Text', text: IDLE[1] })).toBeUndefined()
  await ui.unmount()
})

test('a record in the folder draws the 0.3.2 band, not the idle line', async ($, on) => {
  engine(on, { ...BINDING })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: IDLE[1] })).toBeUndefined()
  expect((await ui.find({ type: 'Button', key: 'mode' }))?.text).toBe('Watch · nothing stopped')
  await ui.unmount()
})

test("the idle line is drawn above another plugin's band in the same slot, not instead of it", async ($, on) => {
  engine(on, {})
  on('ui.render', { component: 'AbovePrompt' }, (_$, e) => {
    const { Text } = _$.ui.resolve(e)
    return <Text>other band</Text>
  })
  await $.session.start({ cwd: ROOT, surface: 'terminal', isInteractive: true })
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect((await ui.find({ type: 'Text', text: IDLE[0] }))?.text).toBe(IDLE[0])
    expect((await ui.find({ type: 'Text', text: 'other band' }))?.text).toBe('other band')
    await ui.unmount()
  }
})
