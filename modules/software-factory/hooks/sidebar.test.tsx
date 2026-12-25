import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'

import type { Board, Row } from '../types'

const PANE = {
  plugin: 'software-factory',
  component: 'Pane',
  requestId: 'software-factory',
  props: {
    title: 'Software factory', isFocused: false, bodyColumns: 48, placement: 'dock',
    scroll: { offset: 0, bodyRows: 40 }, view: {},
  },
} as const

const row = (key: string, title: string, what: string, extra: Partial<Row> = {}): Row =>
  ({ key, title, what, why: '', age: '', url: '', ...extra })

const pull = (n: number, repo = 'hello') => `https://github.com/octocat/${repo}/pull/${n}`
const issue = (key: string) => `https://tracker.example.com/${key}`

// A whole state, as `software-factory sidebar` prints it.
const BOARD: Board = {
  paused: '',
  sets: [row('notes clean-up', '', '3 of 9 done · 2 at work · 4 waits', { age: '6h' })],
  ready: [row('hello#90', 'CSV export', 'approved + green: merge', { url: pull(90) }),
    row('notes#31', 'remove the old theme', 'approved + green: apply, then merge', { url: pull(31, 'notes') })],
  focus: [
    row('hello#72', 'dark mode', 'accept the new screenshots (1)', {
      age: '10m', url: pull(72), detail: 'ready · EX-45 EX-80',
    }),
    row('', '', 'Answer the survey.', { age: '12-13' }),
  ],
  yours: [row('EX-97', 'new theme: move the docs + remove the old one', 'next: the old theme can go · in 3h29m')],
  stalled: [row('hello#2', 'Lint fix', 'fix CI: Lint', {
    age: '1h', url: pull(2), meta: "hello-2's claim lapsed 10m ago",
    prompt: `Run the software factory on EX-2: fix CI: Lint (${pull(2)}).`,
  })],
  next: [row('EX-29', 'test day', 'say go', { why: 'due Thu 12-17', warn: true, tags: ['on hold'] }),
    row('EX-60', 'new theme', 'apply notes#30, then EX-46 and hello#9'),
    row('EX-46', 'release notes', '', { tags: ['blocked'], blocked: 'blocked by EX-29 (on hold)' })],
  agents: [row('hello#72', 'dark mode tests', 'testing', {
    age: '14m', url: pull(72), who: 'a1b2c3d4', detail: 'EX-45 EX-80',
  })],
  waiting: [row('EX-47', 'style guide', 'Mona: who owns the style guide', { age: '12-14' })],
  folds: [
    { id: 'low', label: 'docs drafts (low)', rows: [row('hello#19', 'docs drafts', 'read it and approve')] },
    { id: 'paused', label: 'cleanup paused to 12-22',
      rows: [row('EX-17', 'cleanup', 'paused until 12-22'), row('hello#67', 'cleanup', 'paused until 12-22')] },
  ],
  links: {
    'hello#72': pull(72), 'notes#30': pull(30, 'notes'), 'notes#31': pull(31, 'notes'),
    ...Object.fromEntries(['EX-29', 'EX-46', 'EX-47', 'EX-60', 'EX-97'].map(key => [key, issue(key)])),
  },
  coming: [], pulse: [],
}

const RUN = {
  command: 'software-factory-sidebar', args: '',
  origin: { kind: 'composer' }, presentation: { isFullscreen: true, columns: 160 },
} as const
const START = { cwd: '/', surface: 'terminal', isInteractive: true } as const

// How the command ended; `deny`: it never did, or never started.
type Ran = { exitCode?: number; stdout?: string; stderr?: string } | { deny: string }

// `software-factory <verb>`, as `answer` gives it: a board, or how the command ended. Resolves to the verbs run.
const serve = (on: On, answer: (verb: string) => Board | Ran | Promise<Board | Ran>) => {
  const ran: string[] = []
  const opened: string[] = []
  const notified: string[] = []
  on('command.register', (_, e) => ({ value: { command: e.name } }))
  on('ui.open', (_, e) => (opened.push(e.id), { value: { isPlaced: true } }))
  on('ui.notify', (_, e) => (notified.push(`${e.title}: ${e.text}`), { value: { isSent: true, channel: 'client' } }))
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('tool.register', (_, e) => ({ value: { tool: `mcp__software-factory__${e.name}` } }))
  on('process.hookEnv', () => ({ value: { CLAUDE_PLUGIN_ROOT: '/plugin' } }))
  on('process.run', async (_, e) => {
    expect(e.argv.slice(0, 2)).toEqual(['python3', '/plugin/bin/software-factory'])
    const verb = e.argv.slice(2).join(' ')
    ran.push(verb)
    const said = await answer(verb)
    if ('deny' in said) {
      return said
    }
    const done = 'focus' in said ? { stdout: JSON.stringify(said) } : said
    const whole = { isStdoutTruncated: false, isStderrTruncated: false }
    return { value: { exitCode: 0, stdout: '', stderr: '', ...whole, ...done } }
  })
  return { ran, opened, notified, clock: mock.clock(on) }
}

test('/software-factory-sidebar draws what the command reports, on every surface', async ($, on) => {
  const filled: string[] = []
  const { ran } = serve(on, () => BOARD)
  on('prompt.fill', (_, e) => (filled.push(e.text), { isFilled: true }))

  await $.session.start({ ...START, surface: 'desktop' })
  await $.command.run(RUN)
  expect(ran).toEqual(['sidebar'])

  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...PANE, surface })
    // The header counts the FOCUS rows it heads, nothing folded below.
    expect(await ui.find({ type: 'Text', text: /FOCUS · 2 things for you/ })).toBeDefined()
    // Sections in the order the user reads them: what only their merge is left on, their asks, their sets, the work
    // they carry, then what is stuck, moving, waiting on others and next; the folds last.
    const pane = (await ui.find({ type: 'Box' }))?.text ?? ''
    const at = ['READY TO SHIP', 'FOCUS', 'SETS (1)', 'YOUR TASKS (1)', 'STALLED', 'AGENTS WORKING',
      'WAITING ON OTHERS (1)', 'NEXT UP', 'docs drafts (low)', 'cleanup paused'].map(h => pane.indexOf(h))
    expect(at.every((p, i) => p >= 0 && (i === 0 || p > at[i - 1]!))).toBe(true)
    expect((await ui.find({ key: 'row:focus:hello#72' }))?.text).toMatch(
      /hello#72 dark mode · accept the new screenshots \(1\)https/)
    // A row with no key draws its text on its own line, never a bare chevron.
    expect((await ui.find({ key: 'row:focus:Answer the survey.' }))?.text).toMatch(/Answer the survey\./)
    expect((await ui.find({ key: 'row:sets:notes clean-up' }))?.text).toMatch(
      /notes clean-up 3 of 9 done · 2 at work · 4 waits/)
    expect((await ui.find({ key: 'row:yours:EX-97' }))?.text).toMatch(
      /EX-97 new theme: move the docs \+ remove the old one · next: the old theme can go · in 3h29m/)
    expect(await ui.find({ type: 'Text', text: /claim lapsed/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /NEXT UP/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: /test day · say go · due Thu 12-17/ })).toBeDefined()
    // Due within 2 days: the whole row in warning color; a row with no due date stays plain.
    expect((await ui.find({ type: 'Text', text: /test day · say go/ }))?.props.color).toBe('warning')
    // A blocked row names its blocker last, after its title and words.
    const blocked = await ui.find({ type: 'Text', text: /release notes · blocked by \S*EX-29 \(on hold\)/ })
    expect([blocked !== undefined, blocked?.props.color]).toEqual([true, undefined])
    expect(await ui.find({ type: 'Text', text: /AGENTS WORKING \(1\)/ })).toBeDefined()
    expect((await ui.find({ key: 'row:agents:hello#72' }))?.text).toMatch(/dark mode tests · testing/)
    // An unnumbered row starts with its dash, so a wrapped row reads apart from the next.
    for (const key of ['row:ready:hello#90', 'row:next:EX-60', 'row:agents:hello#72', 'row:waiting:EX-47']) {
      expect((await ui.find({ key }))?.text).toMatch(/^-/)
    }
    // Items and PRs link to their own address, in the key and the text; one with no known address stays text.
    for (const key of ['EX-60', 'EX-46', 'EX-47']) {
      expect((await ui.find({ type: 'Link', text: key }))?.props.href).toBe(issue(key))
    }
    expect((await ui.find({ type: 'Link', text: 'notes#30' }))?.props.href).toBe(pull(30, 'notes'))
    expect((await ui.find({ type: 'Link', text: 'hello#72' }))?.props.href).toBe(pull(72))
    expect((await ui.find({ type: 'Link', text: 'notes#31' }))?.props.href).toBe(pull(31, 'notes'))
    expect(await ui.find({ type: 'Text', text: /EX-46 and hello#9/ })).toBeDefined()
    expect(await ui.find({ type: 'Link', text: 'hello#9' })).toBeUndefined()
    expect(await ui.find({ key: 'fold:others' })).toBeUndefined()
    expect((await ui.find({ key: 'fold:paused' }))?.text).toMatch(/▸ 2\s*cleanup paused to 12-22/)
    // Only the folds the user chose: low and paused.
    expect(await ui.find({ type: 'Text', text: /1-9 l p: open or close/ })).toBeDefined()
    await ui.press({ key: 'prompt-hello#2' })
    await ui.unmount()
  }
  const prompt = BOARD.stalled[0]!.prompt
  expect(filled).toEqual([prompt, prompt])
})

test('a name links only as a whole word, to the address the command gave for it', async ($, on) => {
  const links = {
    'EX-1': issue('EX-1'), 'EX-12': issue('EX-12'), 'EX-12-b': issue('EX-12-b'),
    'hello#7': pull(7), 'mona/hello#7': 'https://github.com/mona/hello/pull/7', 'my.site#7': pull(7, 'my.site'),
  }
  const linksIn = async (what: string, given: Record<string, string>) => {
    now = { ...BOARD, focus: [row('', '', what)], links: given }
    await $.command.run(RUN)
    const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
    const found = (await ui.findAll({ type: 'Link' })).filter(l => Object.values(links).includes(String(l.props.href)))
    await ui.unmount()
    return found.map(l => [l.children.join(''), l.props.href])
  }
  let now: Board = BOARD
  serve(on, () => now)
  await $.session.start(START)
  // The longer name wins over the shorter one it starts with.
  expect(await linksIn('EX-12-b, then EX-1/EX-12 (hello#7): mona/hello#7 my.site#7.', links)).toEqual([
    ['EX-12-b', issue('EX-12-b')], ['EX-1', issue('EX-1')], ['EX-12', issue('EX-12')], ['hello#7', pull(7)],
    ['mona/hello#7', links['mona/hello#7']], ['my.site#7', pull(7, 'my.site')]])
  // Other items and pull requests, which only end or start like one with an address.
  const others = 'EX-123 TEX-1 EX-1.24 hello#77 my-hello#7 my.hello#7 hubot/hello#7 my-site#7 #7'
  expect(await linksIn(others, links)).toEqual([])
  // No pattern of its own: without an address nothing links.
  expect(await linksIn('EX-12 and hello#7', {})).toEqual([])
})

test('nothing in FOCUS says so, whatever sits in a fold', async ($, on) => {
  // Once the header read "2 need you" over "Nothing needs you": it counted folded rows.
  serve(on, () => ({ ...BOARD, focus: [], stalled: [] }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /FOCUS · nothing for you/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /need you/ })).toBeUndefined()
  expect((await ui.find({ key: 'fold:low' }))?.text).toMatch(/▸ 1\s*docs drafts \(low\)/)
  await ui.unmount()
})

test('while everything is paused, that is the first line of the pane', async ($, on) => {
  const paused = 'Everything is paused since 12-24 21:04, until `software-factory pause all --end`'
  let board: Board = { ...BOARD, paused }
  serve(on, () => board)
  await $.session.start(START)
  await $.command.run(RUN)
  let ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Box' }))?.text?.startsWith(paused)).toBe(true)
  await ui.unmount()
  board = BOARD
  await $.command.run(RUN)
  ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /is paused/ })).toBeUndefined()
  await ui.unmount()
})

test('a wrapped row hangs under its text, 4 columns when numbered, else 2; FOCUS rows always wrap', async ($, on) => {
  const long = 'pick the limit for the search index that is built again on every push to the site, after the test day'
  serve(on, () => ({ ...BOARD, focus: [row('EX-32', 'search speed', long)] }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal', props: { ...PANE.props, bodyColumns: 30 } })
  for (const [key, width] of [['row:focus:EX-32', 4], ['row:next:EX-29', 2], ['row:agents:hello#72', 2]] as const) {
    const line = (await ui.find({ key }))?.children?.[0] as any
    const [dash, text] = line.children
    // The dash's box is 2 columns and never shrinks; the text grows beside it, so Ink wraps the
    // text within the width left and each next line starts 2 columns in.
    expect([line.props.gap, dash.props.width, dash.props.flexShrink, text.props.flexGrow])
      .toEqual([undefined, width, 0, 1])
  }
  const focus = (await ui.find({ key: 'row:focus:EX-32' }))?.children?.[0] as any
  expect(focus.children[1].children[0].props.wrap).toBe('wrap')
  expect((await ui.find({ key: 'row:focus:EX-32' }))?.text).toContain(long)
  await ui.unmount()
})

test('a row opens to its detail, and a fold opens to its rows', async ($, on) => {
  serve(on, () => BOARD)
  await $.session.start(START)
  await $.command.run(RUN)
  const dock = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await dock.find({ type: 'Text', text: /a1b2c3d4/ })).toBeUndefined()
  await dock.press({ key: 'row:agents:hello#72' })
  expect(await dock.find({ type: 'Text', text: /EX-45 EX-80 · a1b2c3d4/ })).toBeDefined()
  expect(await dock.find({ type: 'Text', text: /EX-17/ })).toBeUndefined()
  await dock.press({ key: 'fold:paused' })
  expect(await dock.find({ type: 'Text', text: /EX-17/ })).toBeDefined()
  expect(await dock.find({ type: 'Text', text: /read it and approve/ })).toBeUndefined()
  await dock.unmount()
})

test("each fold is its own line, and an opened fold's rows sit right under its header", async ($, on) => {
  // Fold headers once shared one line, and an opened fold's rows printed below the whole bar, away
  // from their header.
  serve(on, () => BOARD)
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  for (const id of ['low', 'paused']) {
    const group = (await ui.find({ key: `group:${id}` })) as any
    expect([group?.props.flexDirection, group?.children?.length]).toEqual(['column', 1])
  }
  await ui.press({ key: 'fold:paused' })
  const paused = (await ui.find({ key: 'group:paused' })) as any
  expect(paused.children.length).toBe(3)
  const pane = (await ui.find({ type: 'Box' }))?.text ?? ''
  const at = ['docs drafts (low)', 'cleanup paused to 12-22', 'EX-17', 'hello#67'].map(h => pane.indexOf(h))
  expect(at.every((p, i) => p >= 0 && (i === 0 || p > at[i - 1]!))).toBe(true)
  await ui.unmount()
})

test('a list that could not be read says why, and never that nothing waits', async ($, on) => {
  let now: Board | Ran = { exitCode: 1, stderr: 'Traceback\nsqlite3.DatabaseError: file is not a database\n' }
  const { clock } = serve(on, () => now)
  await $.session.start({ ...START, surface: 'desktop' })
  const ui = await $.ui.mount({ ...PANE, surface: 'desktop' })
  const shows = async (text: RegExp) => (await ui.find({ type: 'Text', text })) !== undefined
  expect(await shows(/^Reading your list…$/)).toBe(true)
  await $.command.run(RUN)
  expect(await shows(/^Your list could not be read, .*: sqlite3.DatabaseError: file is not a database$/)).toBe(true)
  expect(await shows(/nothing for you/)).toBe(false)
  now = { exitCode: 3 }
  await clock.advance(30_000)
  expect(await shows(/software-factory sidebar exited 3/)).toBe(true)
  // A command that outlasts its time, or never starts.
  now = { deny: 'no answer in 20 s' }
  await clock.advance(30_000)
  expect(await shows(/no answer in 20 s/)).toBe(true)
  // An answer that is not whole.
  now = { stdout: '{"ready": [' }
  await clock.advance(30_000)
  expect(await shows(/^Your list could not be read, .*JSON/)).toBe(true)
  now = BOARD
  await clock.advance(30_000)
  expect([await shows(/could not be read/), await shows(/FOCUS · 2 things for you/)]).toEqual([false, true])
  // The same answer as before the failure draws again.
  now = { exitCode: 3 }
  await clock.advance(30_000)
  now = BOARD
  await clock.advance(30_000)
  expect(await shows(/FOCUS · 2 things for you/)).toBe(true)
  await ui.unmount()
})

test('a notification names only the asks that are new since the last good read', async ($, on) => {
  const more: Board = {
    ...BOARD,
    focus: [...BOARD.focus, row('EX-81', 'banner', 'answer it')],
    stalled: [...BOARD.stalled, row('hello#8', 'docs', 'fix CI: Docs')],
  }
  let now: Board | Ran = BOARD
  const { notified, clock } = serve(on, () => now)
  await $.session.start(START)
  await $.command.run(RUN)
  expect(notified).toEqual([])
  now = more
  await clock.advance(30_000)
  expect(notified).toEqual(['Software factory: EX-81 answer it\nhello#8 fix CI: Docs'])
  // A failed read in between is no reason to name them all again.
  now = { exitCode: 1 }
  await clock.advance(30_000)
  now = more
  await clock.advance(30_000)
  expect(notified.length).toBe(1)
})

test('it reads every 30 seconds while the pane is open, and opens by itself when it was left open', async ($, on) => {
  const { ran, opened, clock } = serve(on, () => BOARD)
  await $.session.start(START)
  await clock.advance(60_000)
  expect([ran, opened]).toEqual([[], []])
  await $.command.run(RUN)
  await clock.advance(60_000)
  expect([ran.length, opened]).toEqual([3, ['software-factory']])
  await $.session.start(START)
  await clock.settle()
  expect(opened.length).toBe(2)
})

test('an answer like the last one draws nothing anew, and a read under way is not started again', async ($, on) => {
  const written: string[] = []
  let now: Board = BOARD
  let takes = 0
  const { ran, clock } = serve(on, async () => (takes && await clock.sleep(takes), now))
  on('state.set', (_, e, next) => (written.push(e.key), next(e)))
  await $.session.start(START)
  await $.command.run(RUN)
  written.length = 0
  await clock.advance(30_000)
  expect(written).toEqual([])
  now = { ...BOARD, focus: [] }
  await clock.advance(30_000)
  expect(written).toEqual(['board'])
  takes = 1_000
  await clock.advance(30_000)
  const before = ran.length
  await $.command.run(RUN)
  expect(ran.length).toBe(before)
})

test('a numbered row draws its `N:` marker in place of the dash, its text and detail beside it', async ($, on) => {
  // FOCUS and STALLED rows once drew `1:`, then the dash wrapped onto a line of its own, and a
  // STALLED row's "no agent on it" and its button sat at the left edge under a lone dash.
  const focus = Array.from({ length: 3 }, (_, i) => row(`EX-${i + 1}`, 'ask', 'answer it'))
  const stalled = Array.from({ length: 7 }, (_, i) => row(`hello#${i + 1}`, 'Lint fix', 'fix CI: Lint',
    { meta: 'no agent on it', prompt: `Run the software factory on hello#${i + 1}.` }))
  serve(on, () => ({ ...BOARD, focus, stalled }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal', props: { ...PANE.props, bodyColumns: 30 } })
  const numbered = [['row:focus:EX-1', '1'], ['row:stalled:hello#1', '4'], ['row:stalled:hello#6', '9']] as const
  for (const [key, hotkey] of numbered) {
    const box = (await ui.find({ key }))! as any
    const [marker, text] = box.children[0].children
    const button = marker.children[0]
    // The marker box holds `10:` and a space; the hotkey Button draws `N:` with no dash beside it.
    expect([marker.props.width, marker.props.flexShrink, button.props.hotkey, button.props.label])
      .toEqual([4, 0, hotkey, ''])
    expect(button.children ?? []).toEqual([])
    expect(text.props.flexGrow).toBe(1)
  }
  // Past 9 rows there is no hotkey: a dash, in the dash's 2 columns.
  const tenth = (await ui.find({ key: 'row:stalled:hello#7' }))! as any
  expect([tenth.children[0].children[0].props.width, tenth.text]).toEqual([2, expect.stringMatching(/^-hello#7/)])
  // The detail and the button sit under the text, in the marker's columns' shadow, not at the edge.
  const under = (await ui.find({ key: 'under:row:stalled:hello#1' }))! as any
  expect(under.props.marginLeft).toBe(4)
  expect(under.text).toMatch(/^no agent on itPut the fix in the prompt$/)
  await ui.unmount()
})

test('a points ask draws a button per value under its FOCUS row, each puts its answer in the prompt', async ($, on) => {
  const filled: string[] = []
  const labels = ['1', '2', '3 (rec)', '5', 'skip']
  const choices = labels.map((label, i) =>
    ({ label, prompt: i < 4 ? `set EX-45 to ${label.split(' ')[0]} points` : 'skip points for EX-45' }))
  const focus = [row('EX-45', 'empty search page', 'set points? (recommended 3: 1 PR)', { choices })]
  serve(on, () => ({ ...BOARD, focus }))
  on('prompt.fill', (_, e) => (filled.push(e.text), { isFilled: true }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ key: 'under:row:focus:EX-45' }))?.text).toBe(labels.join(''))
  await ui.press({ key: 'choice-EX-45-3 (rec)' })
  await ui.press({ key: 'choice-EX-45-skip' })
  expect(filled).toEqual(['set EX-45 to 3 points', 'skip points for EX-45'])
  await ui.unmount()
})

test('COMING UP and the pulse sit under the folds, dim, a passed time and a late watcher in color', async ($, on) => {
  serve(on, () => ({ ...BOARD, links: { ...BOARD.links, 'EX-90': issue('EX-90') },
    coming: [row('EX-90', 'remove the old theme', '', { age: 'now', warn: true }),
      row('EX-29', 'test day', 'due', { age: 'Thu' })],
    pulse: [{ text: 'watcher 52m ago', warn: true }, { text: 'workers 1 build/2' },
      { text: '0 groom/1' }, { text: 'worktrees 3' }] }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  const pane = (await ui.find({ type: 'Box' }))?.text ?? ''
  const at = ['cleanup paused', 'COMING UP', 'now', 'remove the old theme', 'Thu', 'test day due',
    'watcher 52m ago · workers 1 build/2 · 0 groom/1 · worktrees 3'].reduce(
    (found, h) => [...found, pane.indexOf(h, (found.at(-1) ?? -1) + 1)], [] as number[])
  expect(at.every(p => p >= 0)).toBe(true)
  expect((await ui.find({ type: 'Text', text: /^now$/ }))?.props.color).toBe('warning')
  const thu = (await ui.find({ type: 'Text', text: /^Thu$/ }))?.props
  expect([thu?.color, thu?.dimColor]).toEqual([undefined, true])
  expect((await ui.find({ type: 'Text', text: /^watcher 52m ago$/ }))?.props.color).toBe('warning')
  const tail = (await ui.find({ type: 'Text', text: /^ · worktrees 3$/ }))?.props
  expect([tail?.color, tail?.dimColor]).toEqual([undefined, true])
  expect((await ui.find({ type: 'Link', text: 'EX-90' }))?.props.href).toBe(issue('EX-90'))
  await ui.unmount()
})

test('state tags draw before the key in their colors, and a stale file says so in NEXT UP', async ($, on) => {
  const tagged: [string, string][] = [['not groomed', 'error'], ['needs input', 'warning'], ['ready', 'success'],
    ['blocked', 'error'], ['on hold', 'inactive']]
  serve(on, () => ({ ...BOARD, tagsNote: 'tags stale', next: [
    ...tagged.map(([t], i) => row(`EX-${10 + i}`, 'work', 'ready to start', { tags: [t] })),
    row('EX-20', 'CSV export', 'confirm to add to your order', { tags: ['suggested', 'not groomed'] })] }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  for (const [i, [t, color]] of tagged.entries()) {
    const tag = await ui.find({ type: 'Text', text: new RegExp(`^\\[${t}\\] $`) })
    expect(tag?.props.color).toBe(color)
    expect((await ui.find({ key: `row:next:EX-${10 + i}` }))?.text).toMatch(
      new RegExp(`^-\\[${t}\\] \\S*EX-${10 + i} work`))
  }
  // `blocked` is a muted red: the error color, dimmed.
  for (const t of ['suggested', 'blocked']) {
    expect((await ui.find({ type: 'Text', text: new RegExp(`^\\[${t}\\] $`) }))?.props.dimColor).toBe(true)
  }
  expect(await ui.find({ type: 'Text', text: /\(your order\) · tags stale/ })).toBeDefined()
  await ui.unmount()
})

test('the reviews sit last under a line, each PR linked, the reviewed ones dim', async ($, on) => {
  serve(on, () => ({ ...BOARD, pulse: [{ text: 'worktrees 3' }], reviewsNote: 'requests read 3h ago',
    reviews: [row('hello#60', 'faster search', 'mona · +120/-30', { age: '5h', url: pull(60) }),
      row('hello#51', 'rename', 'hubot · ✓ reviewed', { age: '1d', url: pull(51), done: true })],
    links: { ...BOARD.links, 'hello#60': pull(60) } }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  const pane = (await ui.find({ type: 'Box' }))?.text ?? ''
  const at = [
    'worktrees 3', '─'.repeat(45), "Teammates' PRs to review", 'requests read 3h ago', 'faster search', 'rename',
  ].reduce(
    (found, h) => [...found, pane.indexOf(h, (found.at(-1) ?? -1) + 1)], [] as number[])
  expect(at.every(p => p >= 0)).toBe(true)
  expect((await ui.find({ key: 'row:reviews:hello#60' }))?.text).toMatch(
    /^-\S*hello#60 faster search · mona · \+120\/-30\S*↗5h$/)
  expect((await ui.find({ type: 'Link', text: 'hello#60' }))?.props.href).toBe(pull(60))
  expect((await ui.find({ type: 'Text', text: /rename · hubot · ✓ reviewed/ }))?.props.dimColor).toBe(true)
  expect((await ui.find({ type: 'Text', text: /faster search · mona/ }))?.props.dimColor).toBeFalsy()
  expect((await ui.find({ type: 'Text', text: /faster search · mona/ }))?.props.color).toBeUndefined()
  await ui.unmount()
})

test('reviews: a pending review of the user draws orange with findings, green without, else white', async ($, on) => {
  serve(on, () => ({ ...BOARD, reviews: [row('hello#60', 'faster search', 'mona', { drafted: true }),
    row('hello#62', 'add index', 'hubot', { approvable: true }), row('hello#61', 'rename', 'monalisa')] }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /faster search · mona/ }))?.props.color).toBe('warning')
  expect((await ui.find({ type: 'Text', text: /add index · hubot/ }))?.props.color).toBe('success')
  expect((await ui.find({ type: 'Text', text: /rename · monalisa/ }))?.props.color).toBeUndefined()
  await ui.unmount()
})

test('reviews: the button flips oldest first to smallest first and back, each status group in place', async ($, on) => {
  const pr = (n: number, lines: number, extra: Partial<Row> = {}) =>
    row(`hello#${n}`, `PR ${n}`, 'mona', { lines, ...extra })
  const reviews = [pr(1, 500), pr(2, 2), pr(3, 40), pr(4, 0, { warn: true }), pr(5, 1, { done: true })]
  serve(on, () => ({ ...BOARD, reviews }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  const order = async () => {
    const pane = (await ui.find({ type: 'Box' }))?.text ?? ''
    return [1, 2, 3, 4, 5].sort((a, b) => pane.indexOf(`PR ${a} `) - pane.indexOf(`PR ${b} `))
  }
  expect((await ui.find({ key: 'review-sort' }))?.props.label).toBe('oldest first')
  expect(await order()).toEqual([1, 2, 3, 4, 5])
  await ui.press({ key: 'review-sort' })
  expect((await ui.find({ key: 'review-sort' }))?.props.label).toBe('smallest first')
  expect(await order()).toEqual([2, 3, 1, 4, 5])
  await ui.press({ key: 'review-sort' })
  expect(await order()).toEqual([1, 2, 3, 4, 5])
  expect((await ui.find({ type: 'Text', text: /s: sort reviews/ }))).toBeDefined()
  await ui.unmount()
})

test('reviews: the ↻ re-reads every tracked PR from GitHub, then redraws', async ($, on) => {
  let board: Board = { ...BOARD, reviews: [row('hello#60', 'faster search', 'mona')] }
  const { ran } = serve(on, verb => {
    if (verb === 'reviews refresh') {
      board = { ...BOARD, reviews: [row('hello#60', 'faster search', 'mona · ✓ reviewed', { done: true })] }
    }
    return board
  })
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect((await ui.find({ key: 'review-refresh' }))?.props.label).toBe('↻ refresh')
  expect(await ui.find({ type: 'Text', text: /mona · ✓ reviewed/ })).toBeUndefined()
  await ui.press({ key: 'review-refresh' })
  expect(ran).toEqual(['sidebar', 'reviews refresh', 'sidebar'])
  expect(await ui.find({ type: 'Text', text: /mona · ✓ reviewed/ })).toBeDefined()
  expect((await ui.find({ key: 'review-refresh' }))?.props.label).toBe('↻ refresh')
  expect(await ui.find({ type: 'Text', text: /r: refresh reviews/ })).toBeDefined()
  await ui.unmount()
})

test('reviews: a refresh under way says so and runs once; one that fails says why', async ($, on) => {
  const toasts: string[] = []
  const { ran, clock } = serve(on, async verb => {
    if (verb !== 'reviews refresh') {
      return { ...BOARD, reviews: [] }
    }
    await clock.sleep(1_000)
    return { exitCode: 1, stderr: 'Traceback\ngh: not signed in\n' }
  })
  on('ui.toast', (_, e) => (toasts.push(e.text), { value: undefined }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  const label = async () => (await ui.find({ key: 'review-refresh' }))?.props.label
  await ui.press({ key: 'review-refresh' })
  expect(await label()).toBe('refreshing…')
  await ui.press({ key: 'review-refresh' })
  expect(ran.filter(v => v === 'reviews refresh').length).toBe(1)
  // The mod is loaded again halfway: the label must not stay.
  await $.session.start(START)
  expect(await label()).toBe('↻ refresh')
  await clock.advance(1_000)
  expect([toasts, await label()]).toEqual([['The reviews could not be refreshed: gh: not signed in'], '↻ refresh'])
  await ui.unmount()
})

test("the board's ↻ asks the session to refresh it, since that also re-arms the watcher", async ($, on) => {
  const filled: string[] = []
  serve(on, () => BOARD)
  on('prompt.fill', (_, e) => (filled.push(e.text), { isFilled: true }))
  await $.session.start(START)
  await $.command.run(RUN)
  const ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  await ui.press({ key: 'board-refresh' })
  expect(filled).toEqual(['refresh the software-factory board'])
  await ui.unmount()
})

test('reviews: an empty queue says so; no file, no section', async ($, on) => {
  let board: Board = { ...BOARD, reviews: [] }
  serve(on, () => board)
  await $.session.start(START)
  await $.command.run(RUN)
  let ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /^nothing to review$/ })).toBeDefined()
  await ui.unmount()
  board = BOARD
  await $.command.run(RUN)
  ui = await $.ui.mount({ ...PANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /PRs to review|sort reviews/ })).toBeUndefined()
  await ui.unmount()
})
