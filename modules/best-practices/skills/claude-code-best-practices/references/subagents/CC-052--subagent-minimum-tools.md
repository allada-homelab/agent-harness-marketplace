---
type: Best-Practice Rule
title: Minimum tools
description: "`tools` is the minimum needed; reviewers and researchers are read-only."
tags: [least-privilege, permissions]
x-bp-when: subagents
---

**What.** `tools` lists the minimum the subagent needs; reviewers and
researchers get read-only tools.

**Why.** A reviewer with `Edit` can "fix" what it was asked to report,
and every extra tool is one more way a prompt-injected input can act.

**How.** `tools: Read, Grep, Glob` for a reviewer.

**When NOT to apply.** Implementer subagents need write tools — but still
only the ones they use.
