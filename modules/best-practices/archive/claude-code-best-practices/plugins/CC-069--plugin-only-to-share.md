---
type: Best-Practice Rule
title: Make a plugin only to share
description: Make a plugin only to share a setup across repositories or people.
tags: [packaging, configuration]
x-bp-when: plugins
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:44.625712Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:32.640139Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:44.625712Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Package as a plugin only to share a setup across repositories
or people.

**Why.** Standalone skills, agents, hooks and MCP servers work without a
plugin; wrapping them adds a manifest, install step and namespacing for
no gain.

Source: https://code.claude.com/docs/en/plugins
> Skills, subagents, hooks, and MCP servers all work on their own, without a plugin.

Source: https://code.claude.com/docs/en/plugins
> Make one to share your own setup, install it in many projects, or publish versioned releases.

**How.** Keep a one-repo setup in `.claude/`; extract a plugin when a
second repo needs it.

**When NOT to apply.** Never wrap single-repo configuration as a plugin
when `.claude/` already loads it automatically with zero install friction.
