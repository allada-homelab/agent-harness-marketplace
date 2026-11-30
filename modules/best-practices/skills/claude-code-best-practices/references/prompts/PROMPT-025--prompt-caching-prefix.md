---
type: Best-Practice Rule
title: Enable prompt caching and keep the static prefix first
description: "Enable prompt caching (`cache_control: {\"type\": \"ephemeral\"}` or explicit breakpoints) and order static prefix (`tools` -> `system` -> context) before dynamic turns."
tags: [caching, performance]
x-bp-when: api-prompts
---

**What.** Turn on prompt caching for multi-turn, agentic, or shared-prefix
workloads — either with top-level automatic caching
(`cache_control={"type": "ephemeral"}`) or explicit `cache_control`
breakpoints on `tools`, `system`, and static prefix blocks — and order the
request from most static to most dynamic (`tools` -> `system` -> static
documents -> append-only `messages`, see [PROMPT-009](PROMPT-009--per-message-effort.md) and
[PROMPT-010](PROMPT-010--append-only-history.md)).

**Why.** Without `cache_control`, every turn of an agentic loop pays full
input-token cost and prefill latency for the entire tool catalog, system
prompt, and conversation history — up to 10x higher input cost. Putting
volatile data (timestamps, per-request IDs) inside `system` or editing
earlier messages breaks the prefix hash and silently drops cache hits to 0%.

**How.**

```python
resp = client.messages.create(
    model="claude-opus-5-5",
    max_tokens=16000,
    cache_control={"type": "ephemeral"},  # automatic caching on the growing prefix
    tools=static_tools,                   # keep order & schemas identical across turns
    system=[{"type": "text", "text": STATIC_SYSTEM_PROMPT}],
    messages=append_only_messages,
)
```

Verify `usage.cache_read_input_tokens` in logs after turn 2; if it stays
zero, diff the request prefix between turns to find the volatile field.

**When NOT to apply.** One-off, short single-turn requests whose total
prefix sits below the model's minimum cacheable token threshold and is
never reused within the cache TTL.
