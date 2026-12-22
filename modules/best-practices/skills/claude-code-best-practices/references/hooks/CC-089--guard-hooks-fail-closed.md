---
type: Best-Practice Rule
title: "Guard hooks fail closed with `\"onFailure\": \"block\"`"
description: "Set `\"onFailure\": \"block\"` on every hook that enforces a policy, so a hook that cannot start, times out or exits unexpectedly refuses the action."
tags: [error-handling, permissions, hooks]
x-bp-when: hooks
x-bp-requires: claude-code>=2.1.295
generated: {by: "process:rules-sweep", at: "2026-12-21T11:40:24.553750Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:40:24.553750Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** A hook that enforces a policy (a `PreToolUse` guard, or any
`command`, `http` or `mcp_tool` hook meant to refuse an action) sets
`"onFailure": "block"`. The guard script itself exits `0` (allow) or `2`
(refuse) only on purpose; with `set -euo pipefail`
([CC-062](CC-062--hook-output-pipefail.md)) an unexpected failure then blocks.

**Why.** Without the key, a hook that cannot start (a missing script, exit
127), times out, or exits with an unexpected code lets the action through:
the guard is silently skipped. Upstream added the key for command and HTTP
hooks, then for `mcp_tool` hooks:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Added `onFailure: "block"` for command and HTTP hooks: a hook that can't start, times out, or exits with an unexpected code blocks the action instead of letting it through

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Added `"onFailure": "block"` for `mcp_tool` hooks, as for command and HTTP hooks: a hook whose call fails blocks the action

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Improved the error when a PreToolUse hook exits 127, saying its check may not have run

A reviewer can check every guard in `.claude/settings.json` for the key.

**How.**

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
            "command": ".claude/hooks/block-push-main.sh",
            "onFailure": "block"
          }
        ]
      }
    ]
  }
}
```

Observed on Claude Code 2.1.353: settings with the key load with no schema
warning. Not run live: the fail-closed behavior itself, which needs a model
call to trigger the hook.

**When NOT to apply.** A hook that only observes or notifies (logging, a
formatter, an `mcp_tool` hook whose server may drop) should not stop work
when it fails: leave the key off, or set `"onFailure": "continue"`, which
upstream documents for `mcp_tool` hooks that would otherwise block when
their server's connection is lost:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Changed `mcp_tool` hooks to block the action they guard in some cases when their server's connection or session is lost; set `"onFailure": "continue"` on the hook to let the action go ahead
