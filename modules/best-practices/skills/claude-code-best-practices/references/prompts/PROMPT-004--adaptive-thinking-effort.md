---
type: Best-Practice Rule
title: Adaptive thinking and `effort`, not `budget_tokens`
description: Adaptive thinking and `effort`; `budget_tokens` returns a 400 from 4.7 on.
tags: [compatibility, deprecation]
x-bp-when: api-prompts
---

**What.** Use adaptive thinking (`thinking={"type": "adaptive"}`) and
control reasoning depth with `output_config={"effort": ...}` instead of
`thinking.budget_tokens`.

**Why.** On Claude 4.7 and later, setting `budget_tokens` returns a `400`
error. (On Opus 4.6 and Sonnet 4.6 it is deprecated.)

**How.**

```python
resp = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=16000,
    thinking={"type": "adaptive"},
    output_config={"effort": "medium"},
    messages=messages,
)
```

**When NOT to apply.** Older models that predate adaptive thinking require
explicit `budget_tokens`.
