---
type: Best-Practice Rule
title: "Opus 5.5: explore connected apps before acting"
description: "Opus 5.5 multi-app agents: tell the model to explore the connected apps before acting."
tags: [prompting]
x-bp-when: api-prompts
---

**What.** In an Opus 5.5 agent that works across several connected apps
(email, documents, spreadsheets, CRM records), add one system-prompt
sentence telling it to look through the relevant sources, including ones
the task doesn't name, before it changes anything.

**Why.** Anthropic's Opus 5.5 prompting guide: "Claude Opus 5.5 tends to
get to work quickly", while the information a task depends on "often sits
somewhere the request doesn't explicitly mention" (a policy in an old
email thread, a rule on another spreadsheet tab). In Anthropic's testing
the instruction made Opus 5.5 complete noticeably more multi-app tasks
correctly at both `medium` and `max` effort, for slightly more tool calls
and tokens.

**How.** The guide's sentence:

```text
Before taking any action, explore broadly with tool calls: list and open the emails, documents, spreadsheet tabs and records across the available apps that could be relevant to this task, including ones the task does not explicitly mention, and use what you find.
```

**When NOT to apply.** Agents whose searchable records hold untrusted
content: the instruction tells the model to act on what it finds (keep
that content out, or skip the sentence). Also tightly specified tasks,
and models other than Opus 5.5 until their own guide says the same.
