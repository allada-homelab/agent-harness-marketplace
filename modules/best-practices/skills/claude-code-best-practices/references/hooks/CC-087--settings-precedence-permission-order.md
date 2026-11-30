---
type: Best-Practice Rule
title: Know settings precedence and permission evaluation order
description: Know settings precedence (managed > CLI > project local > project > user) and permission evaluation order (`deny` > `ask` > `allow`).
tags: [permissions, configuration]
x-bp-when: hooks
---

**What.** Remember two distinct precedence orders in Claude Code:

1. **Settings merge precedence** (highest to lowest):
   **Managed settings** (policy / MDM) > **CLI flags** >
   **`.claude/settings.local.json`** (uncommitted project local) >
   **`.claude/settings.json`** (committed project) >
   **`~/.claude/settings.json`** (user).
2. **Permission rule evaluation** (first match wins):
   **`deny` > `ask` > `allow`**.

**Why.** Misunderstanding precedence causes silent security or debugging
surprises: adding a broad `allow` in `settings.local.json` cannot override a
`deny` in project or managed settings (which is good), while an uncommitted
`settings.local.json` silently overrides scalar keys from `.claude/settings.json`
during local testing so "works on my machine" diverges from teammates and CI.

**How.**

- Put org-wide non-negotiable guardrails in managed settings.
- Put team-shared defaults in `.claude/settings.json`.
- Put personal machine overrides in `.claude/settings.local.json` (gitignored)
  or `~/.claude/settings.json`.
- Use `deny` to carve out dangerous subcommands even when a wider `allow`
  pattern exists — `deny` always wins over `ask` and `allow`.

**When NOT to apply.** Never ignore precedence when troubleshooting why a
permission prompt, hook, or setting behaved differently than `.claude/settings.json`
— inspect all five scopes before changing rules.
