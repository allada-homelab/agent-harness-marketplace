---
type: Best-Practice Rule
title: Remove legacy steering, per model
description: "Remove legacy steering the target model's guidance names: aggressive tool prompting, and model-specific verification and \"think carefully\" lines."
tags: [prompting, deprecation]
x-bp-when: api-prompts
---

**What.** Remove model-specific prompt lines written to compensate for older
models' under-triggering (see [CC-004](../instructions/CC-004--emphasis-sparingly.md) for general
emphasis hygiene across instruction files):

- "If in doubt, use [tool]" and other aggressive tool prompting —
  current models (from Opus 4.5 on) over-trigger on it.
- Explicit verification instructions — on **Opus 5 only**, which verifies
  well unprompted and over-verifies when told to.
- "Think carefully before answering" in chat system prompts — consider
  removing for **Opus 5.5**, where `effort` is the control.

**Why.** Each of these compensated for a weakness the newer model doesn't
have, and now pushes it too far: extra tool calls, extra verification
passes, slower replies.

**How.** Search the prompt for the phrases above and test removal with
your evals.

**When NOT to apply.** On other models, keep self-check instructions —
Anthropic's guide says they catch errors reliably, especially for code
and math.
