---
type: Best-Practice Rule
title: Every enabled plugin costs context
description: Every enabled plugin's skill, agent and command descriptions cost context every turn.
tags: [context-budget, performance]
x-bp-when: plugins
---

**What.** Keep the number of enabled plugins small and their descriptions
tight; side-effecting skills set `disable-model-invocation: true`.

**Why.** The name and description of every model-invocable skill, agent
and command from every enabled plugin load on every turn.

**How.** Disable plugins you don't use this week; check per-skill cost
with `/skill-doctor`.

**When NOT to apply.** Never leave unused plugins enabled — their skill
and agent descriptions consume prompt budget on every turn regardless of
whether you invoke them.
