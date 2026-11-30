---
type: Best-Practice Rule
title: Injected commands are deterministic, fast and pre-approved
description: Injected commands are deterministic, fast and pre-approved; a failure aborts the invocation.
tags: [performance, permissions]
x-bp-when: skills
---

**What.** Dynamic context injection (an exclamation mark immediately
followed by a backticked command, which runs before Claude sees the
skill) uses only commands that are deterministic, finish well within the
Bash tool's 2-minute timeout, and are pre-approved — `allowed-tools` is
the recommended way. Append `|| true` to a check that is expected to fail
with exit code 2 or higher.

**Why.** Outside auto mode, a command whose permission check isn't
"allow" aborts the whole invocation; in auto mode it does too inside a
forked skill that sets `agent`. With the default `bash` shell any
non-zero exit fails the invocation — except exit 1 from search and
comparison commands, which counts as a normal result. A command killed at
the timeout also aborts it.

**How.** Inject `git status --short` and similar fast, read-only
commands, each matched by an `allowed-tools` pattern.

**When NOT to apply.** Skills with no injected commands, or portable skills
that must run on harnesses without Claude Code's dynamic command injection.
