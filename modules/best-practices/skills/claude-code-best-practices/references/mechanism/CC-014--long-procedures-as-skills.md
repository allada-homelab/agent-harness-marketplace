---
type: Best-Practice Rule
title: Procedures longer than ~10 lines are skills
description: A procedure longer than about 10 lines moves from `CLAUDE.md` into a skill.
tags: [context-budget, documentation]
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:32.016482Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:32.016482Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** A step-by-step procedure longer than about ten lines moves out
of `CLAUDE.md` into a skill.

**Why.** `CLAUDE.md` loads every session; a release runbook used once a
week costs its full length on every turn of every other session. As a
skill, only its description loads until it's needed.

Source: https://code.claude.com/docs/en/best-practices
> A long release procedure sitting in a skill doesn't weigh on your unrelated bug fix the way it would in `CLAUDE.md`.

**How.**

```markdown
# CLAUDE.md
Releases: use the `releasing` skill.
```

**When NOT to apply.** A short procedure every session needs (how to run
one test) stays in `CLAUDE.md`.
