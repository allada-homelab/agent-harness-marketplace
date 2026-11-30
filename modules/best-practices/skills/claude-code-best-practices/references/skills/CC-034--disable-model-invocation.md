---
type: Best-Practice Rule
title: "Side-effecting skills set `disable-model-invocation: true`"
description: "Skills that deploy, commit, push, send, delete or spend set `disable-model-invocation: true`."
tags: [permissions, least-privilege]
x-bp-when: skills
---

**What.** Any skill that deploys, commits, pushes, sends messages,
deletes or spends money sets `disable-model-invocation: true`.

**Why.** Without it Claude can decide on its own that the skill applies
and run it. With it, the skill runs only when the user invokes it — and
its description is also removed from context, so it stops costing tokens
every turn.

**How.**

```yaml
name: deploying
description: Deploys the current branch to staging.
disable-model-invocation: true
```

**When NOT to apply.** Read-only skills and skills whose side effects are
local and reversible can stay model-invocable.
