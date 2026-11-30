---
type: Best-Practice Rule
title: Disconnect servers you don't use
description: Disconnect unused MCP servers; check per-tool cost with `/context all`.
tags: [context-budget, performance]
x-bp-when: mcp
---

**What.** Disconnect MCP servers you aren't using; check the per-tool
cost with `/context all`.

**Why.** Tool search defers tool schemas by default, but loaded tools
still cost context, and each connected server is more surface for
injected content to reach.

**How.** Run `/context all`, find the servers with high cost and no
recent use, and remove them.

**When NOT to apply.** Never leave idle MCP servers connected — each one
expands prompt-injection attack surface and adds tool-listing overhead.
