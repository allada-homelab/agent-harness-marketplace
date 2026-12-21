---
type: Best-Practice Rule
title: Match the hook event to the lifecycle point
description: Match the hook event to the lifecycle point (`PreToolUse` exit 2, `PostToolUse`, `Stop`, `SessionStart`, `PreCompact`) with tight command matching.
tags: [signals, error-handling]
x-bp-when: hooks
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:43.269502Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:30.499937Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:43.269502Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Pick the hook event that matches when the check must run:
`PreToolUse` (exit 2 with reason on stderr) to block an unsafe action before
it executes; `PostToolUse` to format, lint, or react after an edit; `Stop`
to gate turn completion on a verification command; `SessionStart` to inject
dynamic session context; `PreCompact` to snapshot state before compaction.
(See [CC-012](../mechanism/CC-012--every-time-is-hook.md) and [CC-013](../mechanism/CC-013--never-is-deny-or-hook.md) for
when to choose a hook over prose.)

**Why.** Picking the wrong event breaks the guarantee: formatting in
`PreToolUse` runs before the write exists; blocking a push in `PostToolUse`
runs after the remote already received the commits; running a slow test
suite on every `PostToolUse` instead of `Stop` stalls every edit.

Source: https://code.claude.com/docs/en/hooks-guide
> Without a matcher, a hook fires on every occurrence of its event. Matchers let you narrow that down.

Source: https://code.claude.com/docs/en/hooks-guide
> Can block it

**How.** Pair a `PreToolUse` hook with an `"if":` filter ([CC-084](CC-084--hook-if-filter-async.md))
so the script runs only on `git push`, and match branch targets strictly
rather than using loose substring globs:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash",
        "hooks": [
          {
            "type": "command",
            "if": "Bash(git push *)",
            "command": ".claude/hooks/block-push-main.sh"
          }
        ]
      }
    ]
  }
}
```

```bash
#!/usr/bin/env bash
set -euo pipefail
cmd=$(jq -r '.tool_input.command // ""')
if [[ "$cmd" =~ git[[:space:]]+push([^;&|]*)([[:space:]]|:)(main|master)([[:space:]]|$) ]]; then
  echo "Push to a feature branch and open a PR instead of pushing to main." >&2
  exit 2
fi
```

**When NOT to apply.** Steps that require model judgment stay prose (or use
a `prompt`/`agent` hook).
