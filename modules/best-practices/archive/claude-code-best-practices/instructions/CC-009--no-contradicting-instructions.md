---
type: Best-Practice Rule
title: Files that load together don't contradict
description: Files that load together don't contradict each other.
tags: [prompting, configuration]
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:38.445348Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:38.445348Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Check that instructions loaded in the same session — `CLAUDE.md`
at every level, rules, output style, invoked skills — don't conflict.

**Why.** `CLAUDE.md` files at different levels are additive, and Claude
resolves a conflict between them by judgment, so behavior becomes
unpredictable: it follows one file in one session and the other in the
next.

Source: https://code.claude.com/docs/en/memory#write-effective-instructions
> if two instructions contradict each other, Claude may pick one arbitrarily.

**How.**

```text
~/.claude/CLAUDE.md:   "Always squash commits."
./CLAUDE.md:           "Keep one commit per logical change."
→ decide which wins and delete or scope the other.
```

**When NOT to apply.** A deliberate override (a project rule that
narrows a user default) is fine when the narrower file says it overrides.
