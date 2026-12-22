---
type: Best-Practice Rule
title: Know when Claude Code reads AGENTS.md
description: "`AGENTS.md` loads only when no project `CLAUDE.md` or `CLAUDE.local.md` exists; mind double-injection on harnesses like `dsh` when importing `@AGENTS.md`."
tags: [compatibility, configuration]
x-bp-when: claude-md
x-bp-requires: claude-code>=2.1.277
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:39.316544Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.316544Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** By default (Project instructions `claude-md-or-agents-md`),
Claude Code reads `AGENTS.md` and `.claude/AGENTS.md` only when there is
no `CLAUDE.md`, `.claude/CLAUDE.md` or `CLAUDE.local.md` in the working
directory or any directory above it. `~/.claude/CLAUDE.md`, the managed
`CLAUDE.md` and `.claude/rules/` files don't count, and load alongside
`AGENTS.md`. A repository shared with other agents keeps `AGENTS.md` as
the one canonical file, with either no project `CLAUDE.md` or a thin
`CLAUDE.md` that imports it — while checking for double-injection in other
harnesses.

**Why.** One `CLAUDE.local.md` added for personal notes silently stops
Claude reading `AGENTS.md` for that developer. A `CLAUDE.md` that says
"read AGENTS.md" in words leaves it to Claude to open the file. A
`SessionStart` hook that prints `AGENTS.md`, an old workaround, now adds a
second copy. Conversely, harnesses such as `dsh` that load `AGENTS.md`
directly *and* also load `CLAUDE.md` (expanding `@AGENTS.md`) will inject
`AGENTS.md` **twice** when `CLAUDE.md` uses `@AGENTS.md`, wasting context
tokens and duplicating instructions.

Source: https://code.claude.com/docs/en/memory#when-claude-code-reads-agents-md
> By default, Claude reads `AGENTS.md` only when you have no `CLAUDE.md` in your working directory or above it.

Source: https://code.claude.com/docs/en/memory#remove-an-earlier-agents-md-workaround
> remove it. Once Claude reads `AGENTS.md` directly, the hook adds a second copy to the context.

**How.** When only Claude Code plus agents that ignore `CLAUDE.md` (e.g.
Codex) use the repo, import `@AGENTS.md` from `CLAUDE.md`:

```markdown
@AGENTS.md

Claude-only: run `just check` before reporting done.
```

When a harness like `dsh` loads both `AGENTS.md` and `CLAUDE.md`, prefer
keeping `AGENTS.md` alone (no project `CLAUDE.md`) or setting Claude Code's
user/managed `instructionFiles` option to `claude-md-and-agents-md` so
`CLAUDE.md` holds only Claude-specific lines without `@AGENTS.md`:

```json
{
  "pluginConfigs": {
    "cc-plugin-agents-md@builtin": {
      "options": { "instructionFiles": "claude-md-and-agents-md" }
    }
  }
}
```

Before 2.1.285 the plugin ID was `agents-md@builtin`. Note that project
settings ignore `instructionFiles` — it must be set in user or managed
settings (`/config`).

**When NOT to apply.** A repository used only with Claude Code needs no
`AGENTS.md`. `InstructionsLoaded` hooks don't fire for an `AGENTS.md`
read through the setting; import it if a hook must see it.
