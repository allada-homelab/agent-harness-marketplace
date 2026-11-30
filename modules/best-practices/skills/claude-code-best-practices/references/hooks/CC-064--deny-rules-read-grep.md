---
type: Best-Practice Rule
title: Narrow permissions and know tool boundaries
description: Allow specific commands, deny sensitive paths across both `Read` and `Grep` (`Read` deny alone does not block `Bash`/`Grep`), and pair with Bash sandboxing.
tags: [permissions, least-privilege]
x-bp-when: hooks
---

**What.** Allow specific command patterns rather than broad tools (`Bash`),
deny sensitive paths across every file-reading tool (`Read`, `Grep`), pair
with OS-level Bash sandboxing ([CC-085](CC-085--bash-sandboxing.md)) for autonomy, and use
managed settings ([CC-087](CC-087--settings-precedence-permission-order.md)) for org-wide guardrails. Keep `.env*`
untracked in git per
[REPO-024](../../../repo-best-practices/references/hooks-and-bots/REPO-024--env-files-gitignore.md).

**Why.** A broad allow (`Bash`) pre-approves destructive commands. Crucially,
`Read(./.env)` only blocks Claude's `Read` tool — it does **not** block
`Bash` (`cat .env`, `python -c ...`) or `Grep` from reading `.env`. Relying
on `Read(./.env)` alone creates a false sense of secret isolation; OS-level
Bash sandboxing ([CC-085](CC-085--bash-sandboxing.md)) is what enforces filesystem boundaries
against arbitrary shell commands.

**How.**

```json
{
  "permissions": {
    "allow": ["Bash(npm test)", "Bash(git diff *)"],
    "deny": [
      "Read(./.env)",
      "Read(./.env.*)",
      "Grep(./.env*)",
      "Read(./secrets/**)",
      "Grep(./secrets/**)"
    ]
  }
}
```

Pair with [CC-085](CC-085--bash-sandboxing.md) (`sandbox.enabled: true`) whenever `Bash` is
permitted without per-command review.

**When NOT to apply.** Never leave broad tool allows or unguarded secret
files in committed project settings — every contributor and CI run inherits
them.
