---
type: Best-Practice Rule
title: Description says when to delegate
description: A subagent's description says when to delegate to it.
tags: [prompting, documentation]
x-bp-when: subagents
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:35.272572Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:35.272572Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** A subagent file has `name` and `description` frontmatter
(optionally `tools`, `model`, `skills`, `isolation`, `maxTurns`, and more),
and the description says when to delegate to it.

**Why.** The description is what the parent matches a task against;
"Helpful reviewer" never gets chosen, "Use after editing auth code to
check for session-handling bugs" does.

Source: https://code.claude.com/docs/en/sub-agents
> Claude uses each subagent's description to decide when to delegate tasks. When you create a subagent, write a clear description so Claude knows when to use it.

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
