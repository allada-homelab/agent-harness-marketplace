---
type: Best-Practice Rule
title: "Side-effecting skills set `disable-model-invocation: true`"
description: "Skills that deploy, commit, push, send, delete or spend set `disable-model-invocation: true`."
tags: [permissions, least-privilege]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:53.616541Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:33.575791Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.409854Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:53.616541Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Any skill that deploys, commits, pushes, sends messages,
deletes or spends money sets `disable-model-invocation: true`.

**Why.** Without it Claude can decide on its own that the skill applies
and run it. With it, the skill runs only when the user invokes it — and
its description is also removed from context, so it stops costing tokens
every turn.

Source: https://code.claude.com/docs/en/skills#control-who-invokes-a-skill
> Claude can't invoke the skill on its own. Use this for workflows with side effects or that you want to control timing, like `/commit`, `/deploy`, or `/send-slack-message`. |

**How.**

```yaml
name: deploying
description: Deploys the current branch to staging.
disable-model-invocation: true
```

**When NOT to apply.** Read-only skills and skills whose side effects are
local and reversible can stay model-invocable.
