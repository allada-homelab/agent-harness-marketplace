---
type: Best-Practice Rule
title: Change effort per message, not top-level
description: Change effort per message (beta header `mid-conversation-output-config-2026-07-01`, supported models only); a top-level change invalidates the cache.
tags: [caching, compatibility]
x-bp-when: api-prompts
---

**What.** To vary effort within a conversation on a model that supports
it, use per-message effort rather than changing the top-level
`output_config.effort` between requests. Per-message effort is a beta:
send the `mid-conversation-output-config-2026-07-01` header, or the
request returns 400 (`messages.N.output_config: Extra inputs are not
permitted`). Supported models: Fable 5.2, Mythos 5.2, Fable 5.1,
Mythos 5.1, Opus 5.5, Opus 5, Sonnet 5.5 and Haiku 5.5.

**Why.** Changing top-level effort can invalidate all or part of the
prompt cache ([PROMPT-025](PROMPT-025--prompt-caching-prefix.md)), so every change re-pays the
prefix. A per-message change leaves everything before it cached.

**How.** Keep top-level `effort` fixed and add an effort-only `system`
message after everything already sent; the new level applies from the
next user turn with new input:

```json
{"role": "system", "content": [], "output_config": {"effort": "low"}}
```

Keep the message in place on later requests; moving or removing it
invalidates preserved thinking after it.

Source: [Per-message effort](https://platform.claude.com/docs/en/build-with-claude/effort-per-message).

**When NOT to apply.** Single-request calls. Models without per-message
effort (for example Fable 5), Sonnet 5.5 with `thinking:
{"type": "between_tools"}` and Haiku 5.5 with thinking disabled return
400; there, pick one top-level level and keep it.
