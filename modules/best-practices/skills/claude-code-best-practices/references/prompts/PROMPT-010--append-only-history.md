---
type: Best-Practice Rule
title: Keep history append-only
description: Keep history append-only; append mid-conversation `system` messages instead of mutating prefix turns.
tags: [caching]
x-bp-when: api-prompts
---

**What.** Don't edit earlier turns, `system`, or `tools` between requests;
append a mid-conversation `system` message instead.

**Why.** On Fable 5.1, Opus 5.5, Sonnet 5.5, and Haiku 5.5, editing the
prefix invalidates earlier thinking blocks (enforced by default for
accounts created on or after 2026-08-31, opt-in for older ones); on every
model it busts the prompt cache ([PROMPT-025](PROMPT-025--prompt-caching-prefix.md)).

**How.** Keep `system`, `tools`, and prior `messages` byte-identical across
turns, and append a `system` entry when mid-session context changes:

```python
# Append instead of mutating top-level system= or earlier turns.
# A mid-conversation system message must follow a user turn and be last
# (or be followed by an assistant turn), so it goes after the user message.
messages.append({"role": "user", "content": next_user_message})
messages.append({
    "role": "system",
    "content": "The user switched to branch release/2.4; target that branch from now on.",
})
```

**When NOT to apply.** Never mutate the prefix in an active multi-turn loop
— only reset the prefix on deliberate compaction or a brand-new session.
