---
type: Best-Practice Rule
title: Hook output is minimal
description: Hook output is minimal; cap output and use `set -o pipefail` so pipes never mask failures.
tags: [error-handling, context-budget]
x-bp-when: hooks
---

**What.** Return only what Claude needs to act on, cap stdout/stderr length,
and set `set -o pipefail` whenever piping a check through `head` or `tail`
so failures aren't silently turned into exit code 0.

**Why.** Hook output lands directly in Claude's context window; a verbose
linter floods the window on every edit. Meanwhile, writing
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
