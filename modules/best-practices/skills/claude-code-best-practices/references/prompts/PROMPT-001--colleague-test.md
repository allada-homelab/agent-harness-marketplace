---
type: Best-Practice Rule
title: Pass the colleague test
description: Pass the colleague test.
tags: [prompting]
x-bp-when: api-prompts
---

**What.** A colleague with no context could follow the prompt: it states
the task, the audience, the constraints and what done looks like.

**Why.** The model has only what's in the prompt; context that lives in
the author's head produces generic output.

**How.** Hand the prompt to someone outside the project; every question
they ask is a missing line.

**When NOT to apply.** Never — any prompt sent to an API model without
shared background depends entirely on explicit task, constraint, and
completion criteria.
