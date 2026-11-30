---
type: Best-Practice Rule
title: Test triggering both ways, on every model
description: Test triggering in both directions on every model the skill runs on.
tags: [testing, compatibility]
x-bp-when: skills
---

**What.** Test with prompts that should trigger the skill and prompts
that shouldn't, on every model it will run on. Useful tools: the
`skill-creator` plugin (runs evals, tunes the description), `/skill-doctor`
(each skill's context cost and usage, to find unused ones), and
`claude plugin validate <dir>`.

**Why.** A description that fires too broadly costs context and
misdirects; one that never fires is dead weight. Behavior differs by
model.

**How.** Keep a list of should / should-not prompts beside the skill and
re-run it whenever the description changes.

**When NOT to apply.** Skills with `disable-model-invocation: true`
can't auto-trigger, so trigger tests don't apply; their evals still do
([CC-049](CC-049--skill-evals-on-off.md)).
