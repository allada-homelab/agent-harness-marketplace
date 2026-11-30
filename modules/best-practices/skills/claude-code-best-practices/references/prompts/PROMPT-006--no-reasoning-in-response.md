---
type: Best-Practice Rule
title: Don't ask for reasoning in the response
description: Don't ask for reasoning in the response; read summarized thinking.
tags: [prompting, context-budget]
x-bp-when: api-prompts
---

**What.** Don't instruct the model to reproduce its reasoning in the
response. Read summarized thinking blocks instead.

**Why.** On current models, prompts that push the model to write out its
reasoning may be declined with the `reasoning_extraction` refusal
category.

**How.** Remove "show your reasoning step by step in the answer"; request
thinking with `display: "summarized"` and read it from the thinking
blocks. A short explanation of the answer is still fine.

**When NOT to apply.** Never — asking current models to echo internal
chain-of-thought risks `reasoning_extraction` refusals when summarized
thinking blocks already provide safe visibility.
