---
type: Best-Practice Rule
title: Checklists and validation loops for multi-step work
description: Multi-step workflows get a checklist and a validate-fix-repeat loop.
tags: [prompting, testing]
x-bp-when: skills
---

**What.** A multi-step workflow includes a checklist Claude copies and
ticks off, and a validate → fix → repeat loop for quality-critical steps.

**Why.** Without them Claude skips steps in long workflows and lets an
early error flow into everything built on it.

**How.**

```markdown
- [ ] 1. Generate fields.json
- [ ] 2. Run validate.py fields.json — fix and re-run until it passes
- [ ] 3. Fill the form
```

**When NOT to apply.** Single-step skills.
