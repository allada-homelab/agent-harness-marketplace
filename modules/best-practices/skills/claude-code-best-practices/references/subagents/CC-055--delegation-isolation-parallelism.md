---
type: Best-Practice Rule
title: Delegate for isolation or parallelism, not history
description: Delegate for isolation or parallelism, not for history-dependent work; damp over-delegation where the model needs it.
tags: [concurrency, context-budget]
x-bp-when: subagents
---

**What.** Use subagents to keep a noisy side task out of the main context
or to run independent work in parallel. Don't use one for a task that
needs the conversation's history; fork the conversation instead.

**Why.** A subagent starts without the conversation, so a
history-dependent task either fails or needs the history re-explained in
the prompt. Some models over-delegate: Anthropic's guidance tells
prompts for Opus 4.6 and Opus 5 to damp subagent spawning for work that
can be done in a handful of tool calls.

**How.**

```markdown
Do not delegate work you can finish in a handful of tool calls yourself.
```

The prompt line is advisory. For a hard ceiling in unattended runs, set
`CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` (default 20; past it the Agent tool
fails with `Concurrent subagent limit reached`) and
`CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` (default 3 layers; `1` turns nesting
off) in the `env` block of `settings.json`. Both need Claude Code v2.1.217
or later, and the depth default was 1 on v2.1.217-v2.1.218
([env vars](https://code.claude.com/docs/en/env-vars)).

**When NOT to apply.** Models that under-delegate (Opus 4.8 spawns fewer
subagents by default) don't need the damping line.
