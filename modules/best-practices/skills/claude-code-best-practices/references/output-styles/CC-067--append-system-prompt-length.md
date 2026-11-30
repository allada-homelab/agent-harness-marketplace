---
type: Best-Practice Rule
title: Keep `--append-system-prompt` short
description: Keep `--append-system-prompt` short.
tags: [prompting, context-budget]
x-bp-when: output-styles
---

**What.** Use `--append-system-prompt` for a short, invocation-specific
addition.

**Why.** It adds to the default prompt for that invocation only.
Adherence drops as the appended volume grows and when it conflicts with
other instructions.

**How.**

```bash
claude -p "…" --append-system-prompt "Reply in JSON matching schema.json."
```

**When NOT to apply.** Durable session-wide format belongs in an output
style ([CC-018](../mechanism/CC-018--repeated-format-output-style.md)).
