---
type: Best-Practice Rule
title: Auto memory holds learned corrections; team rules stay in CLAUDE.md
description: Auto memory holds one developer's learned corrections; rules the team or CI must follow stay in `CLAUDE.md`.
tags: [memory, configuration]
x-bp-when: claude-md
x-bp-requires: claude-code>=2.1.59
---

**What.** Auto memory is on by default in local sessions: Claude writes
its own notes (`user`, `feedback`, `project`, `reference`) to
`~/.claude/projects/<project>/memory/`, and the first 200 lines or 25KB
of the `MEMORY.md` index load into every session. Let it hold one
developer's corrections and preferences. Put anything the team or CI must
follow in `CLAUDE.md`, and review the notes with `/memory`.

**Why.** Auto memory is machine-local: worktrees of one repository share
it, other machines and cloud environments don't, so a convention that
lives only there never reaches a teammate. It also loads every session
like `CLAUDE.md`, so a stale note steers Claude the same way a stale line
does ([CC-024](CC-024--claude-md-ownership-audit.md)), and index entries past the 200-line or 25KB limit
are dropped on the next load.

**How.** "Remember that the API tests need a local Redis" saves to auto
memory; "add this to CLAUDE.md" writes the shared file. To keep a project
out of auto memory, put this in its settings:

```json
{ "autoMemoryEnabled": false }
```

or set `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1` for one run.

**When NOT to apply.** Sessions where auto memory is already off
(self-hosted environments by default, `claude --bare`) have nothing to
manage. Unattended runs that need the same context every time should
turn it off rather than curate it.
