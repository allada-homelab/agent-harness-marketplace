---
type: Best-Practice Rule
title: "Opus 5.5: start at `medium` effort, leave `max_tokens` headroom"
description: "Opus 5.5: thinking always on, start at `medium` effort, leave `max_tokens` headroom."
tags: [performance, configuration]
x-bp-when: api-prompts
---

**What.** On Opus 5.5, thinking is always on and `thinking: disabled` is
rejected; the default effort is `medium`. Start there, reserve `xhigh`
and `max` for work where a quality gain has been measured, and leave
headroom in `max_tokens` for thinking.

**Why.** Higher effort costs tokens and latency on every request; without
a measured gain it's pure cost. Thinking counts against `max_tokens`, so
a tight limit truncates the answer.

**How.** Anthropic reports that 128,000 `max_tokens` has worked well for
long agentic turns; its migration guide suggests starting at 64,000 for
`xhigh`/`max`.

**When NOT to apply.** Other models have different defaults (Opus 5
defaults to `high`); check the model's page.
