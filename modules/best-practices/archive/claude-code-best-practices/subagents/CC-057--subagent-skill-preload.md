---
type: Best-Practice Rule
title: Preload only skills the subagent uses
description: "`skills:` preloads full skill content; list only skills the subagent uses."
tags: [context-budget]
x-bp-when: subagents
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:36.053427Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:36.053427Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** List in `skills:` only skills the subagent will actually use.

**Why.** `skills:` injects each listed skill's full content into the
subagent at startup — not just the description — so every unused one
costs its whole length.

Source: https://code.claude.com/docs/en/sub-agents#preload-skills-into-subagents
> The full content of each listed skill is injected into the subagent's context at startup, up to the first 32 distinct names in the list.

**How.** `skills: [reviewing-migrations]`, not every skill in the repo.

**When NOT to apply.** Never — preloading unused skills inflates every
subagent turn with irrelevant tokens and dilutes its focused instructions.
