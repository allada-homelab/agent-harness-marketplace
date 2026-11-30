---
type: Best-Practice Rule
title: "\"Never do X\" is a hook, deny rule or managed setting"
description: "\"Never do X\" is a `PreToolUse` hook, deny rules (covering `Read` and `Grep`), OS Bash sandboxing, or managed settings, not only prose."
tags: [hooks, permissions, least-privilege]
---

**What.** A prohibition that must hold — never push to `main`, never read
`.env` — is enforced by a `PreToolUse` hook, permission deny rules, OS-level
Bash sandboxing ([CC-085](../hooks/CC-085--bash-sandboxing.md)), or managed settings
([CC-087](../hooks/CC-087--settings-precedence-permission-order.md)), not only by a sentence in `CLAUDE.md`. Keep
`.env*` out of git tracking per
[REPO-024](../../../repo-best-practices/references/hooks-and-bots/REPO-024--env-files-gitignore.md).

**Why.** Prompted rules can fail in long sessions, in ambiguous situations,
and under prompt injection. Note also a critical permission-rule boundary:
`Read(./.env)` only blocks the `Read` tool — it does **not** stop `Bash`
(`cat .env`) or `Grep` from reading the same file. Pair `Read` + `Grep` deny
rules with a `PreToolUse` hook or OS sandboxing ([CC-064](../hooks/CC-064--deny-rules-read-grep.md),
[CC-085](../hooks/CC-085--bash-sandboxing.md)) for real secret isolation.

**How.**

```json
{
  "permissions": {
    "deny": [
      "Read(./.env)",
      "Read(./.env.*)",
      "Grep(./.env*)",
      "Bash(git push*main*)",
      "Bash(git push*master*)"
    ]
  }
}
```

Combine with Bash sandboxing ([CC-085](../hooks/CC-085--bash-sandboxing.md)) and a `PreToolUse`
hook ([CC-058](../hooks/CC-058--hook-event-selection.md)) where shell commands could otherwise
bypass tool-level path rules.

**When NOT to apply.** Soft preferences ("avoid adding dependencies") can
stay prose; this rule is for invariants whose violation is unacceptable.
