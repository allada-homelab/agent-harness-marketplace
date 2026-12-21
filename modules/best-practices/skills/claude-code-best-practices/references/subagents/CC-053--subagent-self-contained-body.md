---
type: Best-Practice Rule
title: Self-contained body
description: The body is self-contained; the subagent doesn't see the conversation.
tags: [prompting, context-budget]
x-bp-when: subagents
generated: {by: "agent:claude-code", at: "2026-12-21T17:53:36.583510Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:35.563007Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T17:53:36.583510Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** The body (which becomes the subagent's system prompt,
replacing Claude Code's) contains everything the subagent needs beyond
what the parent passes it.

**Why.** A subagent sees only its own prompt, its preloaded skills, what
the parent passes, and the `CLAUDE.md` files the main conversation loads.
The built-in Explore, Plan and web-fetch agents skip those; an agent that
sets `omitClaudeMd: true` loads only managed policy files, plus a
subdirectory's `CLAUDE.md` once it works with files there. It does not
see the conversation, so a body that assumes it ("as discussed") fails.

Source: https://code.claude.com/docs/en/sub-agents#what-loads-at-startup
> Each subagent starts with a fresh, isolated context window. It doesn't see your conversation history, the skills you've already invoked, or the files Claude has already read.

Source: https://code.claude.com/docs/en/sub-agents#what-loads-at-startup

> The built-in Explore, Plan, and `web-fetch` agents skip this. A subagent whose definition sets `omitClaudeMd` loads only the managed policy files, or none at all when the definition comes from managed settings.

Source: https://code.claude.com/docs/en/sub-agents#what-loads-at-startup

> For Explore, Plan, and subagents with `omitClaudeMd`, a subdirectory's `CLAUDE.md` and matching path-scoped rules still load when the subagent works with files there.

**How.** State the goal, inputs, constraints and done-criteria in the
body; have the parent pass file paths explicitly.

**When NOT to apply.** Never — subagents start without parent conversation
history, so implicit context always breaks execution.
