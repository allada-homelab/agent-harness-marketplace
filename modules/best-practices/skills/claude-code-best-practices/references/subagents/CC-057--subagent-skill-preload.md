---
type: Best-Practice Rule
title: Preload only skills the subagent uses
description: "`skills:` preloads full skill content; list only skills the subagent uses."
tags: [context-budget]
x-bp-when: subagents
---

**What.** List in `skills:` only skills the subagent will actually use.

**Why.** `skills:` injects each listed skill's full content into the
subagent at startup — not just the description — so every unused one
costs its whole length.

**How.** `skills: [reviewing-migrations]`, not every skill in the repo.

**When NOT to apply.** Never — preloading unused skills inflates every
subagent turn with irrelevant tokens and dilutes its focused instructions.
