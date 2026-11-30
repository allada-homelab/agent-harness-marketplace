---
type: Best-Practice Rule
title: Tune verbosity and progress updates per model
description: Tune verbosity and progress updates per model.
tags: [prompting]
x-bp-when: api-prompts
---

**What.** Prompt Opus 5 explicitly for conciseness; ask Fable 5.1 for
user-facing progress updates.

**Why.** Opus 5's default responses run longer; Fable 5.1 writes fewer
progress updates than Fable 5 by default. (Opus 5.5 writes progress
updates on its own, but at its default `display: "omitted"` they come back
as empty `thinking` blocks, so an interface that renders them shows
nothing.)

**How.**

```text
Keep responses brief: lead with the answer, at most a short paragraph of support.
```

To show those updates without the reasoning, send the beta header
`thinking-display-updates-2026-08-18` and set `display: "updates"`; only
blocks with non-empty text are progress updates. `"summarized"` returns them
too, mixed with reasoning summaries you can't tell apart. Models write
fewer updates at higher effort and in long tool chains
([thinking](https://platform.claude.com/docs/en/build-with-claude/thinking)).

```python
client.beta.messages.stream(
    model="claude-opus-5-5",
    max_tokens=64000,
    thinking={"type": "adaptive", "display": "updates"},
    messages=messages,
    tools=tools,
    betas=["thinking-display-updates-2026-08-18"],
)
```

**When NOT to apply.** Models whose defaults already match what you want,
and interfaces that show no progress text.
