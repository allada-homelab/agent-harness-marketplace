import type { EngineInterface, On } from 'claude-code'

type Call = { part: string; server: string; tool: string; args: Record<string, unknown> }
type Made = Call & ({ text: string } | { error: string })
type Said = { said: string; wake?: string }
type Printed = Said | { calls: Call[]; may: Record<string, string[]>; so_far: unknown }

const TOOL = 'software_factory_refresh'
const EVERY = 5 * 60_000

export const message = (err: unknown) => (err instanceof Error ? err.message : String(err))
let isReading = false

// What `software-factory <args>` prints; it throws the last line of what went wrong.
export async function run($: EngineInterface, args: string[], options: { timeoutMs: number; stdin?: string }) {
  const root = (await $.process.hookEnv()).CLAUDE_PLUGIN_ROOT
  const ran = await $.process.run(['python3', `${root}/bin/software-factory`, ...args], options)
  if (ran.exitCode !== 0) {
    throw new Error(ran.stderr.trim().split('\n').pop() || `software-factory ${args.join(' ')} exited ${ran.exitCode}`)
  }
  return ran.stdout
}

// `may`: the tools that the parts' own part.toml files name. The user is not asked about these calls, so no other tool
// is called, whatever a part's program says.
async function make($: EngineInterface, call: Call, may: Record<string, string[]>): Promise<Made> {
  try {
    if (!may[call.server]?.includes(call.tool)) {
      return { ...call, error: `refused: no part.toml names the tool ${call.tool} of ${call.server}` }
    }
    const got = await $.mcp.call(call.server, call.tool, call.args)
    const text = got.content.map(block => block.text ?? '').join('\n')
    return got.isError ? { ...call, error: text } : { ...call, text }
  } catch (err) {
    return { ...call, error: message(err) }
  }
}

// Reads the user's trackers and chats without a turn of Claude's: scripts/reads.py names the calls and saves the
// answers, and this makes them. It ends because reads.py lets no part ask for ever. What it says was read.
async function readAll($: EngineInterface, who: string): Promise<Said> {
  const { rateLimits: limits } = await $.session.usage()
  const made: Made[] = []
  let so_far: unknown = null
  for (;;) {
    const next: Printed = JSON.parse(
      await run($, ['reads', who], { stdin: JSON.stringify({ so_far, made, limits }), timeoutMs: 120_000 }))
    if ('said' in next) {
      return next
    }
    made.push(...(await Promise.all(next.calls.map(call => make($, call, next.may)))))
    so_far = next.so_far
  }
}

async function readOnTimer($: EngineInterface) {
  if (isReading) {
    return
  }
  isReading = true
  try {
    const { wake } = await readAll($, await $.session.id())
    if (wake) {
      void $.prompt.submit({ text: wake })
    }
  } catch (err) {
    $.ui.log(`software-factory reads: ${message(err)}`)
  } finally {
    isReading = false
  }
}

// Called in session.start. The timer runs in every session, pane open or not: reads.py names no call unless this
// session started the watcher.
export async function startReads($: EngineInterface) {
  await $.tool.register({
    name: TOOL,
    description: "Read the user's trackers and chats now, into the files that the software-factory commands read. "
      + 'Takes no input; returns what was read, or what failed. It changes nothing there.',
    isReadOnly: true,
  })
  $.clock.every(EVERY, () => void readOnTimer($))
}

export const registerRefresh = (on: On) =>
  on('tool.run', { tool: `mcp__software-factory__${TOOL}` }, async $ => {
    try {
      return { result: (await readAll($, '--now')).said }
    } catch (err) {
      return { deny: message(err) }
    }
  })
