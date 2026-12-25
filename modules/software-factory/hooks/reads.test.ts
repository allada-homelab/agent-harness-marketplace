import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'

const TOOL = 'mcp__software-factory__software_factory_refresh'
const TICKETS = { part: 'tracker', server: 'Example Tracker', tool: 'ListIssues', args: { limit: 50 } }
const CHANNEL = { part: 'chat', server: 'Example Chat', tool: 'ReadChannel', args: { id: 'C0EXAMPLE' } }
const MAY = { 'Example Tracker': ['ListIssues'], 'Example Chat': ['ReadChannel'] }
const START = { cwd: '/', surface: 'terminal', isInteractive: true } as const
const RUN = ['python3', '/plugin/bin/software-factory', 'reads']
const PERIOD = 5 * 60_000
const LIMITS = [{ kind: 'seven_day', percentUsed: 41, resetsAt: '2026-12-20T08:00:00.000Z' }]

// reads.py's part: each answer in turn (the last one again after that), and what it was given. A run `takes` this long.
const serve = (on: On, answers: unknown[], { exitCode = 0, stderr = '', takes = 0 } = {}) => {
  const clock = mock.clock(on)
  const seen: { argv: readonly string[]; given: unknown }[] = []
  const called: string[] = []
  const logged: string[] = []
  const submitted: string[] = []
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('command.register', () => ({ value: { command: 'software-factory-sidebar' } }))
  on('tool.register', () => ({ value: { tool: TOOL } }))
  on('session.id', () => ({ value: 'sess-a' }))
  on('session.usage', () => ({ value: { startedAt: 0, context: { window: 200_000 }, rateLimits: LIMITS } }))
  on('ui.log', (_, e) => {
    logged.push(e.text)
    return { value: undefined }
  })
  on('process.hookEnv', () => ({ value: { CLAUDE_PLUGIN_ROOT: '/plugin' } }))
  on('process.run', async (_, e) => {
    seen.push({ argv: e.argv, given: JSON.parse(e.init?.stdin ?? 'null') })
    if (takes) {
      await clock.sleep(takes)
    }
    const stdout = JSON.stringify(answers[Math.min(seen.length, answers.length) - 1])
    return { value: { exitCode, stdout, stderr, isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('prompt.submit', (_, e) => {
    submitted.push(e.text)
    return { text: e.text }
  })
  on('mcp.call', (_, e) => {
    called.push(e.tool)
    if (e.server === 'Example Gone') {
      throw new Error('no such connector')
    }
    return {
      value: e.server === CHANNEL.server
        ? { content: [{ type: 'text', text: 'Not connected' }], isError: true }
        : { content: [{ type: 'text', text: '{"tickets": []}' }], isError: false },
    }
  })
  return { seen, called, logged, submitted, clock }
}

test('the tool makes the calls that reads.py names until it names none, and returns what it says', async ($, on) => {
  const { seen } = serve(on, [
    { calls: [TICKETS, CHANNEL], may: MAY, so_far: { round: 1 } },
    { calls: [TICKETS], may: MAY, so_far: { round: 2 } },
    { said: 'tracker: 3 tickets' }])
  await $.session.start(START)
  expect(await $.tool.call({ tool: TOOL })).toMatchObject({ result: 'tracker: 3 tickets' })
  const read = { ...TICKETS, text: '{"tickets": []}' }
  // A call that failed is handed back with its error, beside the one that worked, and all of them each time.
  const first = [read, { ...CHANNEL, error: 'Not connected' }]
  expect(seen).toEqual([
    { argv: [...RUN, '--now'], given: { so_far: null, made: [], limits: LIMITS } },
    { argv: [...RUN, '--now'], given: { so_far: { round: 1 }, made: first, limits: LIMITS } },
    { argv: [...RUN, '--now'], given: { so_far: { round: 2 }, made: [...first, read], limits: LIMITS } },
  ])
})

test('a tool that no part.toml names is not called', async ($, on) => {
  const others = [{ ...TICKETS, tool: 'CreateIssue' }, { ...TICKETS, server: 'Example Chat' }, TICKETS]
  const { seen, called } = serve(on, [{ calls: others, may: MAY, so_far: {} }, { said: '' }])
  await $.session.start(START)
  await $.tool.call({ tool: TOOL })
  expect(called).toEqual(['ListIssues'])
  expect(seen[1]!.given).toMatchObject({ made: [
    { error: 'refused: no part.toml names the tool CreateIssue of Example Tracker' },
    { error: 'refused: no part.toml names the tool ListIssues of Example Chat' },
    { text: '{"tickets": []}' }] })
})

test('a call that throws stops no other', async ($, on) => {
  const gone = { ...TICKETS, server: 'Example Gone' }
  const { seen } = serve(on, [
    { calls: [gone, TICKETS], may: { ...MAY, 'Example Gone': ['ListIssues'] }, so_far: {} }, { said: 'done' }])
  await $.session.start(START)
  expect(await $.tool.call({ tool: TOOL })).toMatchObject({ result: 'done' })
  expect(seen[1]!.given).toMatchObject({ made: [{ ...gone, error: expect.any(String) }, { text: '{"tickets": []}' }] })
})

test('the tool says why when the script fails', async ($, on) => {
  serve(on, [null], { exitCode: 1, stderr: 'Traceback\nuser.toml: line 3 can not be read\n' })
  await $.session.start(START)
  expect(await $.tool.call({ tool: TOOL })).toMatchObject({ isError: true, text: 'user.toml: line 3 can not be read' })
})

test('the timer reads with no pane open and names the session, so reads.py decides whether it reads', async ($, on) => {
  const { seen, clock } = serve(on, [{ said: '' }])
  await $.session.start(START)
  await clock.advance(PERIOD - 1)
  expect(seen).toEqual([])
  await clock.advance(1)
  expect(seen).toEqual([{ argv: [...RUN, 'sess-a'], given: { so_far: null, made: [], limits: LIMITS } }])
})

test('a timer that comes round while a read goes on starts no second one', async ($, on) => {
  const { seen, clock } = serve(on, [{ said: '' }], { takes: PERIOD + 1 })
  await $.session.start(START)
  await clock.advance(2 * PERIOD)
  expect(seen.length).toBe(1)
  await clock.advance(PERIOD)
  expect(seen.length).toBe(2)
})

test('a session that a usage limit stopped is told to go on, once for each answer that says so', async ($, on) => {
  const { clock, submitted } = serve(on, [{ said: '', wake: 'Your last turn broke off' }, { said: '' }])
  await $.session.start(START)
  await clock.advance(PERIOD)
  expect(submitted).toEqual(['Your last turn broke off'])
  await clock.advance(PERIOD)
  expect(submitted.length).toBe(1)
})

test('a read of the timer that fails is logged', async ($, on) => {
  const { logged, clock } = serve(on, [null], { exitCode: 1, stderr: 'no Python here' })
  await $.session.start(START)
  await clock.advance(PERIOD)
  expect(logged).toEqual(['software-factory reads: no Python here'])
})
