---
type: Best-Practice Rule
title: Investigate before answering
description: Investigate before answering; never speculate about unopened code.
tags: [prompting]
x-bp-when: api-prompts
---

**What.** Tell the model never to speculate about code it hasn't opened.

**Why.** Without it the model answers from priors and confidently
describes code that doesn't exist.

**How.**

```text
Open and read the relevant files before answering questions about the code.
```

**When NOT to apply.** Questions that don't depend on the codebase.
