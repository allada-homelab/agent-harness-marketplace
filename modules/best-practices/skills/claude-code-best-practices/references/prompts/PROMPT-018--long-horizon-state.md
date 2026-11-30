---
type: Best-Practice Rule
title: Keep long-horizon state in files and git
description: Keep long-horizon state in files and git.
tags: [memory, context-budget]
x-bp-when: api-prompts
---

**What.** For work spanning context windows, keep state in files
(`tests.json`, `progress.txt`) and in git.

**Why.** A fresh context window can rediscover state from files and
commits; state held only in the conversation is lost at the boundary.

**How.** Ask the model to update `progress.txt` and commit at each
milestone.

**When NOT to apply.** Tasks that fit in one context window.
