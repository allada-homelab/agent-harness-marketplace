---
type: Best-Practice Rule
title: "Background knowledge sets `user-invocable: false`"
description: "Background-knowledge skills set `user-invocable: false`."
tags: [context-budget, configuration]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:39.587645Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:33.763182Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.587645Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** A skill that is reference knowledge, with nothing to "run",
sets `user-invocable: false`.

**Why.** It hides the skill from the `/` menu, where it makes no sense as
a command, while Claude can still load it when relevant.

Source: https://code.claude.com/docs/en/skills#control-who-invokes-a-skill
> Only Claude can invoke the skill. Use this for background knowledge that isn't actionable as a command.

Source: https://code.claude.com/docs/en/skills#frontmatter-reference
> Claude Code hides it from the `/` menu

**How.**

```yaml
name: billing-schema
user-invocable: false
```

**When NOT to apply.** Skills a user would reasonably call by name (for
example dual-mode skills that also include an interactive audit command,
which should declare `user-invocable: true` and `argument-hint:`).
