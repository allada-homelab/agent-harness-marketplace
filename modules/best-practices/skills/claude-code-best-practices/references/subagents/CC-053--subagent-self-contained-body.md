---
type: Best-Practice Rule
title: Self-contained body
description: The body is self-contained; the subagent doesn't see the conversation.
tags: [prompting, context-budget]
x-bp-when: subagents
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:35.563007Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:35.563007Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** The body (which becomes the subagent's system prompt,
replacing Claude Code's) contains everything the subagent needs beyond
what the parent passes it.

**Why.** A subagent sees only its own prompt, its preloaded skills, what
the parent passes, and `CLAUDE.md` — except the built-in Explore and Plan
agents and agents that set `omitClaudeMd: true`, which don't load it. It
does not see the conversation, so a body that assumes it ("as discussed")
fails.

Source: https://code.claude.com/docs/en/sub-agents#what-loads-at-startup
> Each subagent starts with a fresh, isolated context window. It doesn't see your conversation history, the skills you've already invoked, or the files Claude has already read.

**How.** State the goal, inputs, constraints and done-criteria in the
body; have the parent pass file paths explicitly.

**When NOT to apply.** Never — subagents start without parent conversation
history, so implicit context always breaks execution.
