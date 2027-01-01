---
type: Best-Practice Rule
title: "\"Never do X\" is a hook, deny rule or managed setting"
description: "\"Never do X\" is a `PreToolUse` hook, deny rules (covering `Read` and `Grep`), OS Bash sandboxing, or managed settings, not only prose."
tags: [hooks, permissions, least-privilege]
generated: {by: "agent:claude-code", at: "2026-12-21T15:37:04.298899Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:31.869194Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:37:04.298899Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** A prohibition that must hold — never push to `main`, never read
`.env` — is enforced by a `PreToolUse` hook, permission deny rules, OS-level
Bash sandboxing ([CC-085](../hooks/CC-085--bash-sandboxing.md)), or managed settings, not only by a sentence in `CLAUDE.md`. Keep
`.env*` out of git tracking per
[REPO-024](../../../repo-best-practices/references/hooks-and-bots/REPO-024--env-files-gitignore.md).

**Why.** Prompted rules can fail in long sessions, in ambiguous situations,
and under prompt injection. Note also a critical permission-rule boundary:
a `Read(./.env)` deny rule also covers Grep, Glob and the Bash readers
Claude Code can analyze (`cat .env`), but not a script that opens the file
itself, and a `Grep(...)` rule with a path matches nothing. Pair `Read` deny
rules with a `PreToolUse` hook or OS sandboxing ([CC-064](../hooks/CC-064--deny-rules-read-grep.md),
[CC-085](../hooks/CC-085--bash-sandboxing.md)) for real secret isolation.

Source: https://code.claude.com/docs/en/best-practices#deterministic-and-non-deterministic-instructions
> Deterministic: you configure the instruction, and Claude Code (the harness) *has* to execute this. This can be a hook, a deny rule, or a managed setting. Claude Code applies this every time, no matter what the model decided to do.

Source: https://code.claude.com/docs/en/permissions#path-rules-that-never-match

> A `Grep(docs/**)` deny rule doesn't stop Grep from searching `docs`. Write the `Edit` or `Read` rule in its place

**How.**

```json
{
  "permissions": {
    "deny": [
      "Read(./.env)",
      "Read(./.env.*)",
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
