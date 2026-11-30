---
type: Best-Practice Rule
title: Confirm before destructive or visible actions
description: Require confirmation before destructive, irreversible or visible actions; forbid `--no-verify`.
tags: [least-privilege, prompting]
x-bp-when: api-prompts
---

**What.** Require confirmation before actions that are destructive, hard
to reverse, or visible to others, and forbid shortcuts such as
`--no-verify`.

**Why.** An autonomous agent will take the shortest path to "done";
without the rule, that includes force-pushing, deleting, or bypassing
hooks.

**How.**

```text
Before deleting files, force-pushing, or posting anything externally, ask first. Never bypass hooks with --no-verify.
```

**When NOT to apply.** Sandboxed environments where every action is
disposable.
