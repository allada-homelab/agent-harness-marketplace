---
type: Best-Practice Rule
title: Standing instructions, not one-shot ones
description: Phrase guidance as standing instructions that cover the whole task.
tags: [prompting]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:40.123720Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:34.331314Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:40.123720Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Phrase guidance as standing instructions covering the whole
task: "after every edit, run the tests", not "run the tests".

**Why.** Claude Code doesn't re-read the skill on later turns; a one-shot
instruction is followed once and then forgotten for the rest of the task.

Source: https://code.claude.com/docs/en/skills#skill-content-lifecycle
> Claude Code does not re-read the skill file on later turns, so write guidance that should apply throughout a task as standing instructions rather than one-time steps.

**How.**

```markdown
For the rest of this task, run `make lint` after every file edit.
```

**When NOT to apply.** Steps that genuinely happen once (initial setup).
