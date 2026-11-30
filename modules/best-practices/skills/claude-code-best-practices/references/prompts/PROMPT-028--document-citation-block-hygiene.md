---
type: Best-Practice Rule
title: Follow API `2026-10-21` block hygiene for `document` and `citations`
description: Under API `2026-10-21`, never emit `document` blocks in `assistant` turns and strip non-empty `citations` arrays on `user`-turn text blocks.
tags: [compatibility, input-validation]
x-bp-when: api-prompts
---

**What.** Under API version `2026-10-21` (and when building portable
conversation replay/compaction pipelines), never emit `document` content
blocks inside `assistant` turns, and strip or omit non-empty `citations`
arrays on `user`-turn text blocks.

**Why.** API version `2026-10-21` enforces stricter role/block validation
and returns a `400` error if a replayed or synthesized `assistant` turn
contains a `document` block or if a `user` text block carries non-empty
`citations` copied verbatim from a previous assistant response. Harnesses
that re-feed serialized assistant output as user context (summaries,
delegated subagent outputs, multi-agent relays) hit runtime `400`s unless
they normalize blocks when changing roles.

**How.**

```python
def sanitize_for_user_turn(blocks: list[dict]) -> list[dict]:
    cleaned = []
    for block in blocks:
        b = dict(block)
        if b.get("type") == "text":
            b.pop("citations", None)  # never send non-empty citations in user text blocks
        cleaned.append(b)
    return cleaned
```

Keep `document` blocks strictly inside `user` (or tool-result) turns, and
when forwarding assistant text into a subsequent `user` message, strip
`citations` first.

**When NOT to apply.** Single-turn calls that never replay assistant blocks
into `user` turns or construct `document` blocks on `assistant` messages.
