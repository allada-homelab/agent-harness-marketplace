---
type: Best-Practice Rule
title: Use `output_config.format` (`json_schema`) for structured outputs
description: "Use `output_config.format` (`type: \"json_schema\"`) for structured JSON outputs, replacing prefill and deprecated `output_format`."
tags: [schema, deprecation]
x-bp-when: api-prompts
---

**What.** When application code expects guaranteed valid JSON matching a
schema, pass `output_config={"format": {"type": "json_schema", "schema": ...}}`
rather than assistant prefill ([PROMPT-003](PROMPT-003--no-assistant-prefill.md)), prompt-only JSON
requests, or the deprecated top-level `output_format` parameter.

**Why.** Prompt-only JSON instructions can still wrap output in markdown
fences or omit required keys; assistant prefill returns `400` from Claude
4.6 onward ([PROMPT-003](PROMPT-003--no-assistant-prefill.md)); and `output_format` is deprecated
in favor of `output_config.format`. Schema-constrained decoding guarantees
parseable JSON matching your contract on every non-refusal response.

**How.**

```python
resp = client.messages.create(
    model="claude-sonnet-5-5",
    max_tokens=2048,
    output_config={
        "format": {
            "type": "json_schema",
            "schema": {
                "type": "object",
                "properties": {
                    "severity": {"type": "string", "enum": ["high", "medium", "low"]},
                    "finding": {"type": "string"},
                },
                "required": ["severity", "finding"],
                "additionalProperties": False,
            },
        }
    },
    messages=[{"role": "user", "content": diff_text}],
)
```

**When NOT to apply.** Free-form prose responses or tool-use turns where
tool input schemas already constrain the structured arguments.
