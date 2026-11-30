---
type: Best-Practice Rule
title: "Background knowledge sets `user-invocable: false`"
description: "Background-knowledge skills set `user-invocable: false`."
tags: [context-budget, configuration]
x-bp-when: skills
---

**What.** A skill that is reference knowledge, with nothing to "run",
sets `user-invocable: false`.

**Why.** It hides the skill from the `/` menu, where it makes no sense as
a command, while Claude can still load it when relevant.

**How.**

```yaml
name: billing-schema
user-invocable: false
```

**When NOT to apply.** Skills a user would reasonably call by name (for
example dual-mode skills that also include an interactive audit command,
which should declare `user-invocable: true` and `argument-hint:`).
