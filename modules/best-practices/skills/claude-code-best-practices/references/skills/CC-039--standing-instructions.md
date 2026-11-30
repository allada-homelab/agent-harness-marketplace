---
type: Best-Practice Rule
title: Standing instructions, not one-shot ones
description: Phrase guidance as standing instructions that cover the whole task.
tags: [prompting]
x-bp-when: skills
---

**What.** Phrase guidance as standing instructions covering the whole
task: "after every edit, run the tests", not "run the tests".

**Why.** Claude Code doesn't re-read the skill on later turns; a one-shot
instruction is followed once and then forgotten for the rest of the task.

**How.**

```markdown
For the rest of this task, run `make lint` after every file edit.
```

**When NOT to apply.** Steps that genuinely happen once (initial setup).
