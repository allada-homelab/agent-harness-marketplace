---
type: Best-Practice Rule
title: "\"Every time X, do Y\" is a hook"
description: "\"Every time X, do Y\" is a hook, not prose; parse tool JSON safely instead of piping `jq` into `xargs`."
tags: [hooks, input-validation]
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:31.705818Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:31.705818Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** An instruction of the form "after every edit, run the formatter"
belongs in a deterministic hook (`PostToolUse` for post-edit actions), not
prose in `CLAUDE.md`. Pass tool JSON safely from stdin per
[CC-061](../hooks/CC-061--hook-input-untrusted.md) — never pipe raw `jq` output into `xargs`.

**Why.** Claude choosing to run a formatter is not the same as the
formatter running. Prose is followed most of the time; a hook runs every
time, including in long sessions where the instruction has drifted out of
attention. Piping unvalidated `jq` output through `xargs` fails on paths
with spaces/quotes, passes literal `"null"` when `file_path` is absent, and
opens shell-injection bugs ([CC-061](../hooks/CC-061--hook-input-untrusted.md)).

Source: https://code.claude.com/docs/en/best-practices#deterministic-and-non-deterministic-instructions
> Deterministic: you configure the instruction, and Claude Code (the harness) *has* to execute this. This can be a hook, a deny rule, or a managed setting. Claude Code applies this every time, no matter what the model decided to do.

**How.**

```json
{
  "hooks": {
    "PostToolUse": [
      {
        "matcher": "Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "bash -c 'file=$(jq -r \".tool_input.file_path // empty\"); [[ -f \"$file\" ]] || exit 0; npx prettier --write -- \"$file\"'"
          }
        ]
      }
    ]
  }
}
```

For anything longer than a one-liner, put the logic in a committed script
(`.claude/hooks/format.sh`) so quoting stays readable and testable. See
[CC-058](../hooks/CC-058--hook-event-selection.md) for hook event selection and
[CC-084](../hooks/CC-084--hook-if-filter-async.md) for `"if":` filters and `"async": true`.

**When NOT to apply.** "Every time" steps that require model judgment
(summarize what changed) stay prose, or use a `prompt`/`agent` hook.
