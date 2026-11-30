---
type: Best-Practice Rule
title: No prefilled final assistant turn
description: No prefilled final assistant turn; it returns a 400 from the 4.6 models on.
tags: [compatibility, deprecation]
x-bp-when: api-prompts
---

**What.** Don't end `messages` with a partial `assistant` turn (such as
`{"role": "assistant", "content": "{"}`) to force JSON or steer formatting.

**Why.** Starting with the Claude 4.6 models, a prefilled final assistant
turn returns a `400` error. (Completed `assistant` messages earlier in the
conversation history are unaffected.)

**How.** End `messages` with a `user` turn and use `output_config.format`
([PROMPT-026](PROMPT-026--structured-output-json-schema.md)) for structured JSON or clear format instructions
in `system`:

```python
resp = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=4096,
    output_config={
        "format": {
            "type": "json_schema",
            "schema": {
                "type": "object",
                "properties": {"summary": {"type": "string"}},
                "required": ["summary"],
                "additionalProperties": False,
            },
        }
    },
    messages=[{"role": "user", "content": "Summarize the incident."}],
)
```

**When NOT to apply.** Legacy workloads pinned to models before 4.6 still
accept assistant prefill.
