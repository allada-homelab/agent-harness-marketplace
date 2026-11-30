---
type: Best-Practice Rule
title: Description says when to delegate
description: A subagent's description says when to delegate to it.
tags: [prompting, documentation]
x-bp-when: subagents
---

**What.** A subagent file has `name` and `description` frontmatter
(optionally `tools`, `model`, `skills`, `isolation`, `maxTurns`, and more),
and the description says when to delegate to it.

**Why.** The description is what the parent matches a task against;
"Helpful reviewer" never gets chosen, "Use after editing auth code to
check for session-handling bugs" does.

**How.**

```yaml
---
name: migration-reviewer
description: Use after a database migration is written, to check it for locking and rollback risk.
tools: Read, Grep, Glob
---
```

**When NOT to apply.** Never — without a clear delegation trigger in
`description`, the parent either ignores the subagent or delegates the wrong
tasks to it.
