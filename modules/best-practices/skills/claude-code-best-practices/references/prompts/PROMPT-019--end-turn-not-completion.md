---
type: Best-Practice Rule
title: A text-only `end_turn` is not completion
description: A text-only `end_turn` is not completion; nudge on open items, at most two or three times.
tags: [prompting, retries]
x-bp-when: api-prompts
---

**What.** In an unattended loop, track open items in a checklist; when
the model ends its turn with text only and items remain, send a nudge
listing them. Cap automatic continuations at two or three.

**Why.** A text-only `end_turn` is a report, not proof the work is done;
treating it as completion ships unfinished work, and nudging without a
cap can loop forever.

**How.** Compare the checklist after each turn; continue at most three
times, then stop and report what's open.

**When NOT to apply.** Interactive sessions where a human reviews each
turn.
