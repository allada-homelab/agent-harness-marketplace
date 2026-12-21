---
type: Best-Practice Rule
title: "Filter hooks with `\"if\":` and run non-blocking work with `\"async\": true`"
description: "Filter tool hooks with `\"if\":` permission patterns and mark non-blocking side-effect hooks `\"async\": true`."
tags: [performance, permissions]
x-bp-when: hooks
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:43.861260Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:31.173570Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:43.861260Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** On tool hooks (`PreToolUse`, `PostToolUse`), add an `"if":`
permission-rule pattern (for example `"if": "Bash(git push *)"` or
`"if": "Edit(*.py)"`) so Claude Code spawns the hook process only when the
tool call matches. Set `"async": true` on side-effect hooks that do not need
to block or alter the tool call (telemetry, desktop notifications,
background indexing).

**Why.** Matching only `"matcher": "Bash"` forks a shell and `jq` process on
*every* Bash command in the session, adding latency even when 99% of calls
are irrelevant. `"if":` filters inside Claude Code before spawning the
command. Likewise, blocking the agent loop for a webhook notification or
background log upload wastes wall-clock time on every turn; `"async": true`
runs it out of band without stalling Claude.

Source: https://code.claude.com/docs/en/hooks-guide#filter-by-tool-name-and-arguments-with-the-if-field
> The `if` field uses permission rule syntax to filter hooks by tool name and arguments together.

Source: https://code.claude.com/docs/en/hooks#run-hooks-in-the-background
> Async hooks can't block or control Claude's behavior: response fields like `decision`, `permissionDecision`, and `continue` have no effect, because the action they would have controlled has already completed.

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
            "command": ".claude/hooks/block-push-main.sh"
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [
          {
            "type": "command",
            "if": "Edit(*.ts)",
            "async": true,
            "command": ".claude/hooks/notify-typecheck.sh"
          }
        ]
      }
    ]
  }
}
```

**When NOT to apply.** Never set `"async": true` on a `PreToolUse` security
gate or a hook whose output Claude must see before its next step — async
hooks cannot block a tool call with exit code 2.
