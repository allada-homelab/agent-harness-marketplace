---
type: Best-Practice Rule
title: Parallel tool calls; never guess parameters
description: Parallel tool calls for independent operations; never guess parameters.
tags: [performance, prompting]
x-bp-when: api-prompts
---

**What.** Encourage parallel tool calls for independent operations, and
tell the model never to guess or use placeholders for missing
parameters.

**Why.** Sequential independent calls waste wall-clock time; a guessed
parameter produces a confident wrong action.

**How.**

```text
Make independent tool calls in parallel. If a required parameter is unknown, ask or look it up; never guess.
```

**When NOT to apply.** Calls that depend on each other's results run in
sequence.
