# switchboard

Coordination for concurrent agent sessions (Claude Code, pi, dsh) on one machine: a registry of who is doing what,
threaded messages between sessions, a ledger of shared-state changes, and leases on
shared local resources such as a dev stack. It informs, and blocks one thing: a Bash command that
changes a leased resource from a session that doesn't hold the lease. On pi and dsh the hooks run
through the maintainer's dotfiles hook runners.

| Part | What it is |
|---|---|
| `bin/switchboard` | The CLI's entry point, on the Bash tool's PATH while the plugin is enabled. A shim that imports the module below, so Python caches its bytecode instead of recompiling it on every hook call. |
| `skills/switchboard/switchboard.py` | The CLI and the hook handlers (Python 3 standard library only). |
| `hooks/hooks.json` | SessionStart registers the session, ends one `/clear` replaced, and injects a short digest; PreToolUse denies a resource-changing Bash command without the lease; UserPromptSubmit and PostToolUse record the session's history (worktree, branch, PRs, tickets, prompts, shared-DB writes) and deliver new posts, and PostToolUse renews the holder's lease; Stop delivers direct posts that arrived during the turn before the session goes idle. |
| `skills/switchboard/` | When and how agents use it; commands and the adapter contract in `references/commands.md`. |
| `test/` | End-to-end tests that drive the CLI and hooks against a temporary state dir and a stand-in adapter. |

Resources come from adapters, Python files in `$SWITCHBOARD_HOME/adapters/` (default
`~/.switchboard/adapters/`). The module ships none: another plugin or the user installs the ones
for their machine. The contract is in `skills/switchboard/references/commands.md`.

## Why it exists

Agent transcripts from machines running several sessions at once showed the same failures:

- **The user was the lock and the message bus.** Sessions started a shared stack on top of one
  that another session was using, and the user relayed "I'm using the stack" and "done with it"
  between sessions by hand.
- **Nothing recorded what was really running**, or which checkout it served.
- **Shared DB state had no owner.** Migration stamps left by one branch were rediscovered
  independently by several sessions.
- **Sessions couldn't see each other's branches, worktrees or progress**, and a question for
  another session went through the user.

Claude Code's built-in `SendMessage` wakes an idle session; switchboard adds what that lacks: a
registry with status lines and each session's history (so any session can answer "who is on
what" and "who touched X"), a persistent feed with threaded direct posts (`post --to`, `reply`,
`post --wait`), the board, the ledger and leases. A direct post reaches a busy session at its next
tool call or, through the Stop hook, before it goes idle; an idle one at its next prompt, unless
the sender wakes it with `SendMessage`. pi and dsh have no wake: a direct post waits for that
session's next prompt or tool call (or its Stop hook).

## What people use it for

| You say, or a session needs | What carries it |
|---|---|
| "When the stack is free, run X" | `lease … join`, then `wait` in the background: the session wakes when its turn comes |
| "Take over the stack now" | `lease … kick --note "<their words>"` gives the turn to the session that kicks, ahead of the queue, and asks the old holder to stop what it started |
| "I'm using the stack", "done with it", or a session hands you a URL to try | `lease … acquire --for-user` makes the lease yours for 2 hours, and no session can change the stack; `release --for-user` ends it |
| "Is the stack on my branch?" | `stack status`: what runs, the checkout it serves and its branch |
| "Which session was on this PR?" | `find <PR, ticket, branch, file or word>` |
| "Pick up where session X left off" | `show X`: its status, worktrees and branches, opened PRs, changes not marked as undone, transcript |
| Two sessions start on one PR, ticket or worktree | the second one is told at once, by name (hook) |
| Test data or a migration stamp left in a shared DB | `ledger add … --rollback`, told to each new holder for a day, and listed by `ledger ls --open` until `ledger undone <id>` |
| Several subagents share one stack | each has its own name and status, and they take turns |
| A session died and left the stack up | `status` says `ABANDONED`: take it without asking anyone |
| First use, no stack described yet | `stack status` names the example adapter to copy; the rest works without one |

## Design notes

- **Identity.** Each session is keyed by the id its harness exports to shell commands:
  `PI_SESSION_ID`, `DSH_SESSION_ID`, `ANTIGRAVITY_CONVERSATION_ID` or `CLAUDE_CODE_SESSION_ID`.
  When a nested session inherits the outer one's variable, the inner harness wins: a pi, dsh or
  agy session launched from Claude uses its own id, and so does a Claude session launched from
  pi, dsh or agy (told apart by the Claude process having been started with that outer id; Linux
  only, elsewhere the outer id wins). Hooks read `session_id` from their stdin, which is the same
  id; the pi, dsh and agy hook runners also export their variable to handlers, which is how a
  hook tells which harness it serves. On Claude the SessionStart hook also exports
  `SWITCHBOARD_SESSION_ID` through `CLAUDE_ENV_FILE` as a fallback. A Claude subagent's
  shell has its parent's variables, and only hook payloads carry its `agent_id`. So the PreToolUse
  hook puts `export SWITCHBOARD_AGENT=…;` in front of a subagent's Bash command that mentions
  switchboard, and the CLI then works as `<session>/<agent>`, a row of its own with the session as
  its `parent`. Hook payloads alone never create that row.
- **Liveness.** Liveness is the harness pid (Claude: `CLAUDE_PID`, else the nearest `claude`
  ancestor; pi: `PI_PID`, set by its hook runner), not a heartbeat, so a crashed holder's lease frees itself without a TTL wait. There
  is no SessionEnd hook (the repo's hook contract has none): an exited process is detected by its
  pid, and `/clear` (pi: `/new`, `/resume`, `/fork`), which keeps the process, by SessionStart seeing a
  new session id in it. A dsh or agy session has no pid of its own (one server hosts many
  sessions), so it counts as live for 12h after it was last seen, like a terminal, and never
  replaces another.
- **Display names.** These come from Claude Code's own registry, `~/.claude/sessions/<pid>.json`,
  so `who` shows the name `SendMessage` takes. That file is internal and undocumented: it is read
  only for display, and every field is optional.
- **State.** SQLite in WAL mode with a busy timeout, and `BEGIN IMMEDIATE` around lease decisions.
  This is safe for many processes on one host. It is not meant for a bind mount into containers.
- **Costs.** Every hook spawns one `python3`. The PreToolUse (Bash only) and PostToolUse hooks do
  no probing: they touch SQLite and call the adapters' pattern matchers. Two git calls run on a
  prompt, on an edit into a different worktree than the last one, and after a branch-moving
  command.
- **Why the lease is enforced.** An advisory note after the command arrives too late: the
  resource is already restarted under its holder. A hook only sees the agent's Bash tool, so the
  user's own terminal is never blocked.

## Checks

```bash
uv run --with pytest pytest modules/switchboard/test
python3 -m unittest discover -s modules/switchboard/test
bin/check.sh
```
