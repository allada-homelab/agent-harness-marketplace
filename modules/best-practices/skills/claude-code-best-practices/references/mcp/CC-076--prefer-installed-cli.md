---
type: Best-Practice Rule
title: Prefer an installed CLI
description: Prefer an installed CLI where it covers the need.
tags: [context-budget, dependencies]
x-bp-when: mcp
---

**What.** Where an installed CLI (`gh`, `aws`, `gcloud`) covers the need,
use it instead of adding an MCP server.

**Why.** The CLI is the most context-efficient option: Claude already
knows how to call it, and it adds no tool definitions to the context.

**How.** Use `gh pr view 123 --json body` rather than a GitHub MCP
server for occasional PR reads.

**When NOT to apply.** When no CLI exists, or the MCP server offers
something the CLI can't (auth flows, structured streaming).
