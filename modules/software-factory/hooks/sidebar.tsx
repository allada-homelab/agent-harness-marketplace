import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Board, Fold, ReviewSort, Row } from '../types'
import { registerRefresh, startReads } from './reads'

const PANE = 'software-factory'
const COMMAND = 'software-factory-sidebar'
const TITLE = 'Software factory'
// Change the tag when Board's fields change: it declines what an earlier version stored.
const board = atom({ plugin: 'software-factory', key: 'board' } as const, null, { shape: 'board-2' })
const isOpen = atom({ plugin: 'software-factory', key: 'isSidebarOpen' } as const, false)
// Rows and folds the person opened, so a refresh keeps them.
const toggled = atom({ plugin: 'software-factory', key: 'toggled' } as const, [] as string[])
const reviewSort = atom({ plugin: 'software-factory', key: 'reviewSort' } as const, 'oldest' as ReviewSort)
const SORT_KEY = 's'
// Set while the reviews ↻ re-reads every tracked PR from GitHub, so its label says so.
const reviewsRefreshing = atom({ plugin: 'software-factory', key: 'reviewsRefreshing' } as const, false)
const REFRESH_KEY = 'r'
// Each status group (open, unchecked, reviewed) keeps its place; smallest sorts within it, by lines changed.
const group = (r: Row) => (r.done ? 2 : r.warn ? 1 : 0)
const sorted = (rows: Row[], by: ReviewSort) =>
  by === 'oldest' ? rows : [...rows].sort((a, b) => group(a) - group(b) || (a.lines ?? 0) - (b.lines ?? 0))
const FOLD_KEYS: Record<Fold['id'], string> = { low: 'l', paused: 'p' }
const foldId = (f: Fold) => `fold:${f.id}`
// A state tag's color; `suggested` and `blocked` draw dim, `blocked` a muted red.
const TAG_COLOR: Record<string, string> = {
  'not groomed': 'error', 'needs input': 'warning', ready: 'success', blocked: 'error', 'on hold': 'inactive',
}
const DIM_TAGS = new Set(['suggested', 'blocked'])
const message = (err: unknown) => (err instanceof Error ? err.message : String(err))

// Finds the names `links` holds, each as a whole word: hello#7 is not in hello#77, my-hello#7 or
// octocat/hello#7, which are other pull requests, nor EX-1 in EX-1.24. A slash parts two of the names
// (EX-1/EX-2). The longest name wins.
function namesIn(links: Record<string, string>) {
  const names = Object.keys(links).sort((a, b) => b.length - a.length)
    .map(n => n.replace(/[\\^$.*+?()[\]{}|]/g, '\\$&')).join('|')
  return names ? new RegExp(`(?<![\\w.-]|(?<!${names})/)(${names})(?!\\w|\\.\\d)`) : undefined
}

// The asks shown at the last refresh, so a notification names only new ones.
let shown: Set<string> | undefined
let lastOutput: string | undefined
let running = false
let isPaneOpen = false

// What `software-factory <verb>` prints; it throws the last line of what went wrong.
async function run($: EngineInterface, verb: string[], timeoutMs: number) {
  const root = (await $.process.hookEnv()).CLAUDE_PLUGIN_ROOT
  const ran = await $.process.run(['python3', `${root}/bin/software-factory`, ...verb], { timeoutMs })
  if (ran.exitCode !== 0) {
    throw new Error(ran.stderr.trim().split('\n').pop() || `software-factory ${verb.join(' ')} exited ${ran.exitCode}`)
  }
  return ran.stdout
}

async function refresh($: EngineInterface) {
  if (running) {
    return
  }
  running = true
  try {
    const output = await run($, ['sidebar'], 20_000)
    if (output === lastOutput) {
      return
    }
    const next: Board = JSON.parse(output)
    const asks = [...next.focus, ...next.stalled].map(r => `${r.key} ${r.what}`.trim())
    const fresh = shown ? asks.filter(a => !shown!.has(a)) : []
    shown = new Set(asks)
    if (fresh.length > 0) {
      void $.ui.notify(fresh.join('\n'), { title: TITLE })
    }
    await update($, board, () => next)
    lastOutput = output
  } catch (err) {
    lastOutput = undefined
    await update($, board, () => ({ error: message(err) }))
  } finally {
    running = false
  }
}

// The watcher's per-poll job, run now: re-read every tracked PR, then redraw.
async function refreshReviews($: EngineInterface) {
  if (await read($, reviewsRefreshing)) {
    return
  }
  await update($, reviewsRefreshing, () => true)
  try {
    await run($, ['reviews', 'refresh'], 120_000)
  } catch (err) {
    $.ui.toast(`The reviews could not be refreshed: ${message(err)}`)
  } finally {
    await update($, reviewsRefreshing, () => false)
  }
  await refresh($)
}

async function openPane($: EngineInterface) {
  isPaneOpen = true
  await $.ui.open({ id: PANE, title: TITLE })
  await refresh($)
}

export const register: Register = on => {
  registerRefresh(on)

  on('session.start', async ($, e, next) => {
    // A reload mid-refresh would leave the label stuck.
    await update($, reviewsRefreshing, () => false)
    await $.command.register({
      name: COMMAND,
      description: 'Show your work beside the chat: what is ready to ship, what needs you, what stalled, '
        + 'what agents are doing, what is next',
    })
    await startReads($)
    // Long-lived work starts in session.start; this timer polls only while the pane is open.
    $.clock.every(30_000, () => void (isPaneOpen && refresh($)))
    if (await read($, isOpen)) {
      void openPane($)
    }
    return next(e)
  })

  on('command.run', { command: COMMAND }, async $ => {
    await update($, isOpen, () => true)
    await openPane($)
    return { text: 'Software factory sidebar opened.' }
  })

  on('ui.close', async ($, e, next) => {
    const closed = await next(e)
    if (e.id === PANE && e.origin.kind === 'person') {
      isPaneOpen = false
      shown = lastOutput = undefined
      await update($, isOpen, () => false)
    }
    return closed
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Button, Link, Text } = $.ui.resolve(e)
    const data = await read($, board)
    const flipped = await read($, toggled)
    const sortBy = await read($, reviewSort)
    const reviewsBusy = await read($, reviewsRefreshing)
    if (data === null) {
      return <Text dimColor>Reading your list…</Text>
    }
    if ('error' in data) {
      return <Text color="error">Your list could not be read, and is tried again within 30 seconds: {data.error}</Text>
    }
    const opened = (id: string) => flipped.includes(id)
    const toggle = (id: string) =>
      void update($, toggled, ids => (ids.includes(id) ? ids.filter(x => x !== id) : [...ids, id]))
    const fill = (text: string) => void $.prompt.fill({ text, mode: 'insert' })
    // Text with each name that has an address linked to it; any other stays text.
    const names = namesIn(data.links)
    const linked = (text: string) => (names ? text.split(names) : [text]).map((part, i) =>
      i % 2 === 0 ? part : <Link key={String(i)} href={data.links[part]!}>{part}</Link>)
    // A row: its marker, then its tags, key, title, the one thing to do and why, what blocks it, its keys and PRs
    // linked. The marker is the row's button (a Button cannot hold a Link): pressing it opens the
    // detail. A numbered row's marker is its hotkey (`1:`), any other's a dash. It sits in a
    // fixed-width box, so a row that wraps, and its detail, hang under its text. FOCUS rows always
    // wrap; the rest show one line until opened. The row's own link and age sit at the right.
    type Look = { color?: 'warning' | 'error'; hotkey?: string; wrap?: boolean }
    const line = (list: string, r: Row, { color, hotkey, wrap }: Look = {}) => {
      const id = `row:${list}:${r.key || r.what}`
      const open = opened(id)
      const text = [r.title, r.what, r.why, r.blocked].filter(Boolean).join(' · ')
      const more = [r.detail, r.who].filter(Boolean).join(' · ')
      // A NEXT UP row due within 2 days draws in warning color, like an ask.
      // A teammate's PR with the user's pending review draws orange when the review has comments, green when
      // it has none.
      const warm = r.warn || r.drafted ? 'warning' : r.approvable ? 'success' : undefined
      const tone = color ?? warm
      // A numbered row's marker (`1:`, up to `10:`) takes 4 columns, a dash 2; its lines hang from there.
      const width = hotkey ? 4 : 2
      return (
        <Box key={id} flexDirection="column">
          <Box flexDirection="row">
            <Box width={width} flexShrink={0}>
              {hotkey
                ? <Button key={id} plain hotkey={hotkey} label="" onPress={() => toggle(id)} />
                : <Button key={id} plain onPress={() => toggle(id)}><Text color={tone}>-</Text></Button>}
            </Box>
            <Box flexGrow={1} flexShrink={1} minWidth={0}>
              <Text wrap={open || wrap ? 'wrap' : 'truncate-end'} color={warm} dimColor={r.done}>
                {(r.tags ?? []).map(t => (
                  <Text key={t} color={TAG_COLOR[t]} dimColor={DIM_TAGS.has(t)}>{`[${t}] `}</Text>
                ))}
                {r.key ? <Text bold color={tone}>{linked(r.key)} </Text> : ''}
                {linked(text)}
              </Text>
            </Box>
            {r.url && (
              <Box flexShrink={0} marginLeft={1}>
                <Link href={r.url}>↗</Link>
              </Box>
            )}
            <Box flexShrink={0} marginLeft={1}>
              <Text dimColor>{r.age}</Text>
            </Box>
          </Box>
          {((open && more) || r.meta || r.prompt || r.choices) && (
            <Box key={`under:${id}`} flexDirection="column" marginLeft={width}>
              {open && more && <Text dimColor>{more}</Text>}
              {r.meta && <Text dimColor>{r.meta}</Text>}
              {r.prompt && (
                <Box>
                  <Button key={`prompt-${r.key}`} onPress={() => fill(r.prompt!)}>
                    Put the fix in the prompt
                  </Button>
                </Box>
              )}
              {r.choices && (
                <Box flexDirection="row" gap={1}>
                  {r.choices.map(c => (
                    <Button key={`choice-${r.key}-${c.label}`} onPress={() => fill(c.prompt)}>
                      {c.label}
                    </Button>
                  ))}
                </Box>
              )}
            </Box>
          )}
        </Box>
      )
    }
    // Asks take hotkeys 1-9 in the order shown: FOCUS, then stalled.
    const digit = (i: number) => (i < 9 ? String(i + 1) : undefined)
    const n = data.focus.length
    // A section: its bold heading and dim note, then its rows; drawn only when it has rows.
    const part = (list: string, rows: Row[], heading: string, note = '',
      head: { color?: 'error'; dimColor?: boolean } = {},
      look: (r: Row, i: number) => Look = () => ({})) => rows.length > 0 && (
      <Box flexDirection="column">
        <Text bold {...head}>{heading}{note && <Text dimColor> {note}</Text>}</Text>
        {rows.map((r, i) => line(list, r, look(r, i)))}
      </Box>
    )
    return (
      <Box flexDirection="column" gap={1}>
        <Box overflowY="scroll" flexDirection="column" gap={1} paddingRight={3}>
          {data.paused && <Text key="paused" bold color="warning">{data.paused}</Text>}
          {part('ready', data.ready, `READY TO SHIP (${data.ready.length})`, '', {}, () => ({ wrap: true }))}
          <Box flexDirection="column">
            <Box flexDirection="row" gap={1}>
              <Text bold color="warning">
                FOCUS · {n === 0 ? 'nothing for you' : `${n} ${n === 1 ? 'thing' : 'things'} for you`}
              </Text>
              {/* Asks the session: it reads trackers and chats, and re-arms the watcher so it asks GitHub at once. */}
              <Button key="board-refresh" plain label="↻ refresh board"
                onPress={() => fill('refresh the software-factory board')} />
            </Box>
            {data.focus.map((r, i) => line('focus', r, { color: 'warning', hotkey: digit(i), wrap: true }))}
          </Box>
          {part('sets', data.sets, `SETS (${data.sets.length})`, 'started with one yes', {}, () => ({ wrap: true }))}
          {part('yours', data.yours, `YOUR TASKS (${data.yours.length})`, 'work you carry')}
          {part('stalled', data.stalled, `STALLED (${data.stalled.length})`, "an agent's turn, and none is on it",
            { color: 'error' }, (_, i) => ({ color: 'error', hotkey: digit(n + i) }))}
          {part('agents', data.agents, `AGENTS WORKING (${data.agents.length})`, '', { dimColor: true })}
          {part('waiting', data.waiting, `WAITING ON OTHERS (${data.waiting.length})`)}
          {part('next', data.next, 'NEXT UP', `(your order)${data.tagsNote ? ` · ${data.tagsNote}` : ''}`)}
          {data.folds.length > 0 && (
            <Box flexDirection="column">
              {data.folds.map(f => (
                <Box key={`group:${f.id}`} flexDirection="column">
                  <Box key={foldId(f)} flexDirection="row" gap={1}>
                    <Button key={foldId(f)} plain hotkey={FOLD_KEYS[f.id]} onPress={() => toggle(foldId(f))}
                      label={`${opened(foldId(f)) ? '▾' : '▸'} ${f.rows.length}`} />
                    <Text>{linked(f.label)}</Text>
                  </Box>
                  {opened(foldId(f)) && f.rows.map(r => line(f.id, r))}
                </Box>
              ))}
            </Box>
          )}
          {data.coming.length > 0 && (
            <Box flexDirection="column">
              <Text bold dimColor>COMING UP</Text>
              {data.coming.map((r, i) => (
                <Text key={`coming:${i}`} wrap="truncate-end">
                  <Text color={r.warn ? 'warning' : undefined} dimColor={!r.warn}>{r.age}</Text>
                  <Text dimColor> {linked([r.key, r.title, r.what].filter(Boolean).join(' '))}</Text>
                </Text>
              ))}
            </Box>
          )}
          {data.pulse.length > 0 && (
            <Text key="pulse" wrap="truncate-end">
              {data.pulse.map((p, i) => (
                <Text key={String(i)} color={p.warn ? 'warning' : undefined} dimColor={!p.warn}>
                  {`${i ? ' · ' : ''}${p.text}`}
                </Text>
              ))}
            </Text>
          )}
          {data.reviews && (
            <Box flexDirection="column">
              <Text dimColor>{'─'.repeat(Math.max(1, e.props.bodyColumns - 3))}</Text>
              <Box flexDirection="row" gap={1}>
                <Text bold>
                  Teammates' PRs to review{data.reviewsNote && <Text dimColor> {data.reviewsNote}</Text>}
                </Text>
                <Button key="review-sort" plain hotkey={SORT_KEY}
                  onPress={() => void update($, reviewSort, by => (by === 'oldest' ? 'smallest' : 'oldest'))}
                  label={sortBy === 'oldest' ? 'oldest first' : 'smallest first'} />
                <Button key="review-refresh" plain hotkey={REFRESH_KEY} onPress={() => void refreshReviews($)}
                  label={reviewsBusy ? 'refreshing…' : '↻ refresh'} />
              </Box>
              {data.reviews.length === 0
                ? <Text dimColor>nothing to review</Text>
                : sorted(data.reviews, sortBy).map(r => line('reviews', r))}
            </Box>
          )}
        </Box>
        <Text dimColor>
          {e.props.isFocused ? '' : 'ctrl+x tab, then '}
          1-9 {data.folds.map(f => FOLD_KEYS[f.id]).join(' ')}: open or close
          {data.reviews ? ` · ${SORT_KEY}: sort reviews · ${REFRESH_KEY}: refresh reviews` : ''} · arrows scroll
        </Text>
      </Box>
    )
  })
}
