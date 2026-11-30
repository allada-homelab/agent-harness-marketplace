---
type: Best-Practice Rule
title: Evaluate with the skill on and off
description: At least three evals, each run with the skill on and off.
tags: [testing]
x-bp-when: skills
---

**What.** Write at least three eval prompts that exercise real gaps. Run
each in a fresh session with the skill on, and again with it off
(`skillOverrides` set to `"off"` for it).

**Why.** Without the off run there's no evidence the skill changes
anything; a skill can cost context on every turn while adding nothing.

**How.**

```json
{ "skillOverrides": { "reviewing-migrations": "off" } }
```

**When NOT to apply.** Never skip baseline evals on a skill you intend to
keep — without an off run you cannot prove the skill earns its context cost.
(`skillOverrides` doesn't apply to plugin skills; use `claude plugin eval`,
see [CC-073](../plugins/CC-073--plugin-validate-eval-ci.md), which runs a no-plugin baseline.)
