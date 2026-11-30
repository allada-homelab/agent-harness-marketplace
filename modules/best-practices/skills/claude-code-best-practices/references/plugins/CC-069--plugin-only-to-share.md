---
type: Best-Practice Rule
title: Make a plugin only to share
description: Make a plugin only to share a setup across repositories or people.
tags: [packaging, configuration]
x-bp-when: plugins
---

**What.** Package as a plugin only to share a setup across repositories
or people.

**Why.** Standalone skills, agents, hooks and MCP servers work without a
plugin; wrapping them adds a manifest, install step and namespacing for
no gain.

**How.** Keep a one-repo setup in `.claude/`; extract a plugin when a
second repo needs it.

**When NOT to apply.** Never wrap single-repo configuration as a plugin
when `.claude/` already loads it automatically with zero install friction.
