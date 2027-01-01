---
type: Best-Practice Rule
title: Freedom matches risk
description: "Freedom matches risk: exact commands for fragile steps, heuristics for judgment."
tags: [prompting, error-handling]
x-bp-when: skills
---

**What.** Fragile operations get exact commands; judgment calls get
heuristics.

**Why.** Loose prose on a fragile operation lets Claude improvise a flag
or skip a step; exact commands on a judgment task force steps that don't
fit the case.

**How.**

```markdown
Run exactly: `python scripts/migrate.py --verify --backup`. Do not add flags.
```

**When NOT to apply.** Never invert freedom and risk — under-specifying
fragile operations causes breakage while over-specifying judgment calls
causes brittle behavior.
