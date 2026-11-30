---
type: Best-Practice Rule
title: Keep scope minimal
description: Keep scope minimal; validate only at system boundaries.
tags: [prompting, input-validation]
x-bp-when: api-prompts
---

**What.** Forbid unrequested features, refactors, abstractions,
docstrings, and defensive code for cases that can't happen; validate only
at system boundaries.

**Why.** Capable models overreach: a one-line fix arrives with a
refactor that has to be reviewed and may break something.

**How.**

```text
Make only the changes requested. Don't refactor, add features, or add error handling for impossible cases.
```

**When NOT to apply.** Open-ended "improve this module" tasks.
