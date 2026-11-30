---
type: Best-Practice Rule
title: Cap an agentic loop with `task_budget`
description: Cap a whole agentic loop with the advisory `output_config.task_budget` (beta); `max_tokens` stays the hard per-request limit.
tags: [resource-limits, context-budget]
x-bp-when: api-prompts
---

**What.** For long agentic loops, set `output_config.task_budget` (beta
header `task-budgets-2026-03-13`): one token budget for the whole loop,
covering thinking, tool calls, tool results and output. The model sees a
running countdown and finishes gracefully as it runs out. It is advisory;
`max_tokens` stays the hard per-request cap. Supported on Opus 4.7 and
later, Sonnet 5.5, Haiku 5.5, Fable and Mythos 5 and 5.1; not on Sonnet
5, the 4.6 models or Haiku 4.5.

**Why.** `effort` sets how hard Claude thinks per step, not how much work
it does across steps, so a loop without a budget can run long and stop
mid-action at `max_tokens`. A budget that is too small has the opposite
failure: Claude may decline the task, scope it down hard or stop early.
The minimum is 20,000 tokens; less returns a 400.

**How.** Set it once on the first request and let the server count;
decrementing it client-side under-reports the budget and breaks the
prompt cache. Pass `remaining` only after your own code compacts the
history.

```python
client.beta.messages.stream(
    model="claude-opus-5-5",
    max_tokens=128000,
    output_config={"effort": "high", "task_budget": {"type": "tokens", "total": 64000}},
    messages=messages,
    betas=["task-budgets-2026-03-13"],
)
```

**When NOT to apply.** Single-turn requests, unsupported models, and
Claude Code or Cowork sessions, which don't support task budgets.
