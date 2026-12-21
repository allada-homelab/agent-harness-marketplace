---
type: Best-Practice Rule
title: Minimum tools
description: "`tools` is the minimum needed; reviewers and researchers are read-only."
tags: [least-privilege, permissions]
x-bp-when: subagents
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:35.401383Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:35.401383Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** `tools` lists the minimum the subagent needs; reviewers and
researchers get read-only tools.

**Why.** A reviewer with `Edit` can "fix" what it was asked to report,
and every extra tool is one more way a prompt-injected input can act.

Source: https://code.claude.com/docs/en/best-practices
> Give a custom subagent in `.claude/agents/` only `tools: Read, Grep, Glob`. Now it's a reviewer that can't edit anything, and that limit is enforced by Claude Code rather than requested in a prompt.

**How.** `tools: Read, Grep, Glob` for a reviewer.

**When NOT to apply.** Implementer subagents need write tools — but still
only the ones they use.
