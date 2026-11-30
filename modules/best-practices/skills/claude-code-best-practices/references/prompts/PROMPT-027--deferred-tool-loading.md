---
type: Best-Practice Rule
title: "Use `defer_loading: true` + `tool_search` for large tool catalogs"
description: "Set `defer_loading: true` on non-core tools and pair with server-side `tool_search` for large API tool catalogs."
tags: [context-budget, performance]
x-bp-when: api-prompts
---

**What.** When an API agent exposes dozens or hundreds of tools, mark
non-core tools with `"defer_loading": true` and include a server-side
tool search tool (`tool_search_tool_bm25` or `tool_search_tool_regex`;
server tools take their fixed name) so the model discovers and loads only the tool schemas
needed for the current task.

**Why.** Sending 50+ full JSON tool schemas on every turn consumes tens of
thousands of input tokens before the user says a word, degrades tool-choice
accuracy, and bloats cache writes. Server-side `tool_search` keeps the core
prefix tiny and loads specialized schemas on demand without breaking the
append-only prefix ([PROMPT-010](PROMPT-010--append-only-history.md), [PROMPT-025](PROMPT-025--prompt-caching-prefix.md)).

**How.**

```python
tools = [
    {"type": "tool_search_tool_bm25_20251119", "name": "tool_search_tool_bm25"},
    # Always-loaded core tool
    {"name": "read_file", "description": "Read a workspace file.", "input_schema": read_schema},
    # Deferred specialized tool (loaded on demand when searched)
    {
        "name": "stripe_refund_charge",
        "description": "Issue a full or partial refund for a Stripe charge ID.",
        "input_schema": refund_schema,
        "defer_loading": True,
    },
]
```

Keep deferred tool names and leading description sentences keyword-rich so
`tool_search` matches them accurately (the same principle as
[CC-082](../mcp/CC-082--mcp-description-length.md)).

**When NOT to apply.** Small toolsets (roughly fewer than 10–15 concise
tools) where the full catalog costs little and an extra search round-trip
adds unnecessary latency.
