---
type: Best-Practice Rule
title: Procedures longer than ~10 lines are skills
description: A procedure longer than about 10 lines moves from `CLAUDE.md` into a skill.
tags: [context-budget, documentation]
---

**What.** A step-by-step procedure longer than about ten lines moves out
of `CLAUDE.md` into a skill.

**Why.** `CLAUDE.md` loads every session; a release runbook used once a
week costs its full length on every turn of every other session. As a
skill, only its description loads until it's needed.

**How.**

```markdown
# CLAUDE.md
Releases: use the `releasing` skill.
```

**When NOT to apply.** A short procedure every session needs (how to run
one test) stays in `CLAUDE.md`.
