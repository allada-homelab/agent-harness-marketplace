# switchboard commands

Every command acts as the current session (`PI_SESSION_ID`, `DSH_SESSION_ID` or
`CLAUDE_CODE_SESSION_ID`, whichever the harness sets). Run from a plain terminal,
it acts as `<user>-terminal`, which can hold leases and post like any session.

| Command | Does |
|---|---|
| `who [--all]` | The overview. Each active session: name (and, for a Claude Code session, the `SendMessage` name when it differs), latest worktree@branch, last seen, busy/idle, held lease, its status or else its last prompt, its latest PR and ticket. Then each lease and what is observed running. Sessions quiet for over 6h are folded away unless `--all`. |
| `show <session> [-n N] [--prompts]` | One session, live or ended, by name, id or id prefix: status, last prompt, cwd, transcript path, history (worktrees, branches, PRs, tickets; `--prompts` adds prompts), last posts and ledger entries. |
| `find <term> [-n N]` | Sessions that touched `<term>` (ticket, PR, branch, worktree, file, word) in their history, prompts, status, posts or ledger entries, newest first, with up to 3 matches each. |
| `whoami` | Your name, session id, pid. |
| `doing "<text>" [--announce]` | Set your one-line status; `--announce` also posts it. Empty text clears it. `stack acquire --purpose` sets it when unset. |
| `name <new>` | Rename yourself in switchboard (not in `SendMessage`). |
| `post "<text>"` (or `send`) `[--to <session>] [--topic <t>] [--wait <dur>]` | Post to the feed; `--to` delivers to one live session only (name or id prefix) and says when it will land and, for a Claude Code session, the `SendMessage` name that wakes it (a pi or dsh session cannot be woken). `--wait` blocks until that session replies, printing the reply; exit 3 at the timeout. |
| `reply <id> "<text>"` | Answer post `#<id>`; it goes to that post's author only, marked `(re #<id>)`. |
| `feed [-n N] [--all] [--id N]` | Recent posts to everyone and to you (`--all`: every post); `--id` prints one post in full (delivered posts are cut at 300 characters and name it). |
| `ledger add "<what>" [--resource R] [--rollback "<undo>"]` | Record a change to shared state; with `--resource` it is also posted. `--rollback "none needed"` when there is nothing to undo; anything else, such as `none possible: …`, stays listed as open. |
| `ledger undone <id>…` | Mark recorded changes as undone, once you ran the undo. |
| `ledger ls [--open] [-n N] [--resource R] [-v]` | Recent entries; `--open`: only changes nobody marked as undone; `-v` shows the full observed snapshot. |
| `stack <verb>` | `lease <resource> <verb>` for the one installed adapter's resource. |
| `lease <resource> status` | Holder, queue with estimated start times, what the adapter observes running, mismatches, last ledger entries. |
| `lease <resource> join --est <dur> --purpose "<p>"` | Queue (FIFO). Re-joining updates your estimate and purpose. |
| `lease <resource> leave` | Leave the queue. A `wait` that still runs stops, exit 2. |
| `lease <resource> wait [--timeout <dur>]` | Block until you hold it (polls every 15 s); exit 3 at the timeout (default 240m). Run it in the background. |
| `lease <resource> acquire [--purpose P] [--ttl <dur>]` | Take it now if it is free and it is your turn (nobody is queued before you, or each of them let 12 minutes pass). Exit 1 otherwise, with the reason. |
| `lease <resource> acquire --for-user [--purpose P] [--ttl <dur>]` | The user holds it, not you: for 2h unless `--ttl` says otherwise. From your own lease it goes to them at once, ahead of the queue; that ends your lease and records no result, so `post` yours. When they already hold it, this extends it and never shortens it. |
| `lease <resource> release --for-user --result "<their words>" --state "<s>"` | End the user's lease, from any session, when they say they are done. |
| `lease <resource> renew [--ttl <dur>]` | Extend your lease (default 60m; 2h for the user, in a terminal; without `--ttl` it never shortens it). `acquire --ttl` on a lease you hold extends it too. |
| `lease <resource> release --result "<r>" --state "<s>"` | Give it up; records the result, the shared-state statement and an observed snapshot, posts them, and tells the next in queue. `--note` and `--summary` are aliases of `--result`. `--state` is what is left running or was reset, with the command that showed it, or the literal `NOT checked`. A release of an adapter's resource without it is refused. |
| `lease <resource> kick --note "<why>"` | Remove someone else's lease and tell them directly to stop what they started for it. The next turn is yours, ahead of the queue: `acquire` it, or `leave`. It also works on a free resource with a queue. Ask them or the user first; it does not stop their processes. `--reason` and `--result` are aliases. |
| `digest` | What a new session is shown at start. |

A duration `<dur>` is minutes (`90`) or `90m`, `2h`, `1h30m`; `--ttl`, `--minutes` and `--est` are
aliases on `join`, `acquire` and `renew`. Any resource name works with `lease`; only an adapter's
resource is enforced and probed.

## Lease semantics

- A lease lasts `max(est, 60)` minutes unless `--ttl` says otherwise. Each tool call by the holder
  renews it, so it lapses 60 minutes after the holder goes quiet.
- A lapsed lease on an adapter's resource stays with its holder while the resource serves a
  checkout's code or the probe can't tell. That ends when the holder was quiet for 2 hours, its
  process ended, or someone `kick`s it. A session older than 0.14.0 does not check this.
- Each place in the queue has 12 minutes to take a free resource, counted from the release or the
  lapse; then the next one may take it. The one that missed its turn keeps its place.
- A lease the user holds (`--for-user`, or `acquire` in a plain terminal) ends when its time is up,
  also while the resource is in use: no tool call renews it, and it is no session's, so every session's
  commands on the resource are denied. Whoever takes it after that is told to tell them. A session older
  than 0.18.0 respects it for at most 12 hours, and can keep it theirs for up to 2 hours after it was given.
- It ends early when its holder's Claude Code or pi process exits (the pid is gone) or `/clear`
  (pi: `/new`, `/resume`, `/fork`) replaces the holder session in the same process. One dsh server
  hosts many sessions, so a dsh session has no pid: it counts as live for 12h after it was last seen. An ended holder's lease is free to the first
  in the queue. A takeover is recorded, tells the last holder, and prints what still runs.
- Releasing or losing a lease never stops anything. The observed snapshot in the ledger says what
  was left running. `release` prints what is still running, and warns (and posts, as
  `UNACCOUNTED`) when an observed fact whose name contains `alembic` changed since your `acquire`,
  or when your shared-DB writes have no `ledger add` describing them.
- While the resource runs with no lease, `status` and the session banner name the last holder and
  its release note. They call it `ABANDONED` when that session is gone, what runs is what it left (the
  same checkouts, seen running when the lease ended), and no live session sits in, edited in or ran a
  command on a checkout it serves. A live session that has noted no command yet counts as working there. One limit: a resource that somebody restarted by hand from that
  same checkout, with no lease, looks the same. Acquiring it then records that you adopted it and tells that session.
- A lease or ledger post reaches only sessions that touched its ticket or used its resource; an
  `opened <url>` post, those that worked in that repo or touched that PR. Posts written by hand
  reach every session, and `feed` shows everything. An `acquire` of an adapter's resource prints what
  others changed in shared state in the last day.
- `switchboard stack acquire … && <command>` (or `wait`) is allowed as one call: the command runs only
  when the lease was taken. With `;`, `|`, `||` or a newline it is denied.
- Each denied command is recorded as a `deny` ledger entry (`ledger ls --resource <r>`), so a
  pattern that matches a command that doesn't change the resource can be found and fixed.
- The gate is off inside a dev container, which has its own empty state.

## Subagents (Claude Code)

A subagent that runs a `switchboard` command is recorded under its own name, `<session>/<type>-<id>`:

- `who` prints its `doing` line under its session's.
- It queues and holds leases for itself. Another subagent of the same session waits its turn, and so
  does the session's own command on the resource.
- A lease its session holds covers it: it needs none of its own, and it can't release that one.
- Its session can `acquire` a lease the subagent holds at once, without a queue. Agree on that in the
  brief; the subagent's next command on the resource still runs, under the session's lease.
- It gets the posts sent to its name, at its next tool call. Posts to everyone go to its session.
- When it finishes, a lease it still holds passes to its session, which gets a post about it. When
  another subagent of the session is queued for it, it is freed for the queue instead. An
  interrupted subagent may not count as finished: its session can `acquire` what it held.

## Adapters

An adapter is a Python file in `$SWITCHBOARD_HOME/adapters/` (default `~/.switchboard/adapters/`)
that defines one leased resource. Every `*.py` there is loaded; `SWITCHBOARD_ADAPTERS=a,b` loads
only those stems, and `none` loads none. An adapter that fails to load guards nothing, so every
session is warned at its start and at each prompt. [example-adapter.py](example-adapter.py) is a
working one for a compose project: copy it, set its first lines, extend its patterns with your
project's own start and stop commands, and check it with `switchboard stack status`. With no adapter, everything but enforcement and probing
still works.

| Name | Required | Contract |
|---|---|---|
| `RESOURCE` | yes | The lease name, e.g. `"dev-stack"`. |
| `applies(cwd) -> bool` | yes | Whether a session in `cwd` works where the resource lives. Gating and warnings apply only there. |
| `classify(command) -> str \| None` | yes | For a Bash command, a verb phrase such as `"starts or stops"` when it changes the resource (the deny reads "that command starts or stops the shared dev-stack"), else `None`. Called before every Bash call, so keep it to pattern matching. |
| `probe() -> dict` | yes | A read-only look at what is running: `running` (bool or `None` for unknown), `summary` (one line), `served_from` (checkout paths the running copy serves), `facts` (name → value, recorded at acquire and release). An exception is reported as `probe failed`, never raised. |
| `shared_writes(command) -> list[str]` | no | Shared-state resources a Bash command wrote to; each becomes a `write` ledger entry. |
| `warn(command, cwd) -> str \| None` | no | An advisory shown before a command runs; never blocks. |

## State

One SQLite file, `$SWITCHBOARD_HOME/switchboard.db` (default `~/.switchboard/`). It is safe to
delete: sessions re-register on their next prompt (their history is lost). Host only: sessions
inside a dev container don't see it.

## What the hooks record

- **Session start:** cwd, git worktree and branch, transcript path. A different session that ran
  in the same process (before `/clear`, or pi's `/new`) is ended and its leases released. A
  subagent with its own session id (dsh) is not registered.
- **Each prompt:** what the user typed (first 1,000 characters; not the reports of background tasks
  and other sessions, which arrive the same way), ticket ids (`AI-3217`) and PR URLs in it,
  the worktree and branch of the cwd when they changed. After a session's first 10 minutes, a reminder (at most
  hourly) when it moved to a branch it had not worked on and `doing` is unset or older than that. Its
  subagents' branches don't count: they are recorded apart, as `subagent branch`.
- **Each Bash call:** the checkouts it runs in or names, the first time.
- **Each tool call:** an Edit or Write into another git worktree notes that worktree and
  branch; `git checkout|switch|worktree add`, `pr-flow start` and `gh pr checkout` re-read the
  branch (from `pr-flow start ok <path>` when given); `gh pr create` and `pr-flow open` note the
  PR URL from the output and post `opened <url>`.
- **Who else is on it:** the first time a session touches a PR, a ticket or a linked worktree, it is
  told which other live session claimed it (`ticket:AI-3217`), opened it, names it in `doing` (a PR as `#12`,
  `PR 12` or its URL) or worked in that worktree, and was active in the last 6 hours. It informs and never blocks.
- **Your unseen posts:** when a session has not seen a post you sent it with `--to` after 15
  minutes, you are told once, with how to wake it.
- **Turn end (Stop):** when a direct post to the session arrived during the turn, the turn
  continues with the unread posts so it can act or reply before going idle; broadcasts alone
  wait for the next prompt, and so do replies alone in a turn the hook already continued.

A worktree or branch is recorded when it changes, a PR or ticket the first time a session
touches it.
