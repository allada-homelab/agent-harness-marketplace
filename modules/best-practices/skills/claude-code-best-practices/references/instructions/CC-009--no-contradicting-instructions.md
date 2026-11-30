---
type: Best-Practice Rule
title: Files that load together don't contradict
description: Files that load together don't contradict each other.
tags: [prompting, configuration]
---

**What.** Check that instructions loaded in the same session — `CLAUDE.md`
at every level, rules, output style, invoked skills — don't conflict.

**Why.** `CLAUDE.md` files at different levels are additive, and Claude
resolves a conflict between them by judgment, so behavior becomes
unpredictable: it follows one file in one session and the other in the
next.

**How.**

```text
~/.claude/CLAUDE.md:   "Always squash commits."
./CLAUDE.md:           "Keep one commit per logical change."
→ decide which wins and delete or scope the other.
```

**When NOT to apply.** A deliberate override (a project rule that
narrows a user default) is fine when the narrower file says it overrides.
