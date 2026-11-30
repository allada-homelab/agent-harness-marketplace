---
type: Best-Practice Rule
title: Solve generally, not for the test
description: Ask for a general solution; never hard-code to tests.
tags: [prompting, testing]
x-bp-when: api-prompts
---

**What.** Ask for a general solution, forbid hard-coding to tests, and
ask the model to report a bad test rather than work around it.

**Why.** An agent optimizing for green tests can special-case the test
inputs; the suite passes and the code is wrong.

**How.**

```text
Implement a general solution. Never hard-code values for tests. If a test looks wrong, say so instead of working around it.
```

**When NOT to apply.** Never — reward-hacking tests produces broken
production code that passes CI.
