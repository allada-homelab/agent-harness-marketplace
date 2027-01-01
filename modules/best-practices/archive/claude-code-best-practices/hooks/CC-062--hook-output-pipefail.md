---
type: Best-Practice Rule
title: Hook output is minimal
description: Hook output is minimal; cap output and use `set -o pipefail` so pipes never mask failures.
tags: [error-handling, context-budget]
x-bp-when: hooks
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:00.229210Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:00.229210Z", x-bp-against: "Claude Code hooks reference 2026-12-20"}
sources:
  - {id: "hooks-reference", resource: "https://code.claude.com/docs/en/hooks"}
---

**What.** Return only what Claude needs to act on, cap stdout/stderr length,
and set `set -o pipefail` whenever piping a check through `head` or `tail`
so failures aren't silently turned into exit code 0.

**Why.** Plain stdout from an exit-0 hook reaches Claude only on
`UserPromptSubmit`, `UserPromptExpansion`, `SessionStart` and `PostModelSwitch`
(`PreCompact` stdout feeds the compaction summary); on `PostToolUse` Claude sees
the hook's stderr only when it exits 2. Where output does reach Claude, a
verbose linter floods the window on every edit, and output past 10,000
characters is replaced by a file path and a preview of the first 2,000
characters, which Claude is not asked to read, so anything it must see has to
fit under the cap
([hooks reference](https://code.claude.com/docs/en/hooks)). Meanwhile, writing
`npx eslint "$file" | head -20` without `pipefail` exits `0` because `head`
succeeds even when `eslint` failed, silently swallowing the error.

**How.**

```bash
#!/usr/bin/env bash
set -euo pipefail
file=$(jq -r '.tool_input.file_path // empty')
[[ -f "$file" ]] || exit 0
out=$(npx eslint -- "$file" 2>&1) || {
  printf '%s\n' "$out" | head -n 20 >&2
  exit 2
}
```

**When NOT to apply.** Never — unbounded hook output wastes context tokens
on every invocation, and masked pipeline exit codes break hook enforcement.
