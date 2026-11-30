---
type: Best-Practice Rule
title: A `Stop` hook must be able to pass and check `stop_hook_active`
description: A `Stop` hook checks `stop_hook_active` from stdin, prints an actionable message, and gives a realistic way to pass.
tags: [error-handling, signals]
x-bp-when: hooks
---

**What.** Every `Stop` hook must check `.stop_hook_active` from its JSON
stdin (exiting `0` if already active when appropriate to avoid infinite
loops), print a clear actionable failure message on stderr, and give Claude
a realistic command to satisfy the gate.

**Why.** When a `Stop` hook blocks completion, Claude continues and triggers
`Stop` again with `"stop_hook_active": true` in the hook input. Without
guarding against re-entry or giving a satisfiable condition, a failing gate
loops until Claude Code hits its override cap (8 consecutive blocks with no
tool call, configurable via `CLAUDE_CODE_STOP_HOOK_BLOCK_CAP`), wasting
turns and still bypassing the check.

**How.**

```bash
#!/usr/bin/env bash
set -euo pipefail
input=$(cat)
if jq -e '.stop_hook_active == true' >/dev/null <<<"$input"; then
  exit 0
fi
if ! make test >/dev/null 2>&1; then
  echo "Tests fail; run 'make test' and fix the failures before stopping." >&2
  exit 2
fi
```

**When NOT to apply.** Never skip a realistic pass condition — an
unsatisfiable `Stop` hook only burns turns until the override cap triggers.
(If you intentionally want a `Stop` hook to re-verify fixes after Claude
runs tool calls, guard on a bounded counter or file state instead of exiting
unconditionally on `stop_hook_active`.)
