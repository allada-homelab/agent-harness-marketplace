---
type: Best-Practice Rule
title: "Isolate parallel writer subagents with `isolation: worktree` and bound runs with `maxTurns`"
description: "Isolate parallel writer subagents with `isolation: worktree` and bound every custom subagent with `maxTurns`."
tags: [concurrency, resource-limits, filesystem]
x-bp-when: subagents
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:52.752329Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:36.432914Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:52.752329Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** On subagents that edit files and may run in parallel, set
`isolation: worktree` so each run gets its own git worktree and branch
without colliding on the main checkout. Set an explicit `maxTurns` cap on
every custom subagent so a stuck retry loop cannot run indefinitely.

**Why.** Two writer subagents editing the same working directory overwrite
each other's changes, corrupt build caches, and leave dirty git state that
fails tests unpredictably. Without `maxTurns`, a subagent hitting a flaky
test or ambiguous requirement can burn dozens of turns and thousands of
tokens before timing out.

Source: https://code.claude.com/docs/en/sub-agents
> giving it an isolated copy of the repository.

Source: https://code.claude.com/docs/en/sub-agents
> marks the returned output as partial, and Claude can resume the subagent to continue its work.

**How.**

```yaml
---
name: module-implementer
description: Implements an isolated module change and runs its unit tests.
tools: Read, Edit, Write, Grep, Glob, Bash
isolation: worktree
maxTurns: 25
---
```

Read-only reviewers and researchers don't need `isolation: worktree`, but
still benefit from a tight `maxTurns` (e.g. `10`–`15`).

**When NOT to apply.** Read-only subagents (`Read`, `Grep`, `Glob`) don't
modify files and shouldn't pay worktree creation cost; a sequential writer
intended to leave edits directly in the user's current dirty tree also
skips `isolation: worktree` (still set `maxTurns`).
