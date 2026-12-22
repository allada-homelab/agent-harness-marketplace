---
type: Best-Practice Rule
title: Prefer an installed CLI
description: Prefer an installed CLI where it covers the need.
tags: [context-budget, dependencies]
x-bp-when: mcp
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:52.660013Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:31.388586Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:44.179861Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:52.660013Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Where an installed CLI (`gh`, `aws`, `gcloud`) covers the need,
use it instead of adding an MCP server.

**Why.** The CLI is the most context-efficient option: Claude already
knows how to call it, and it adds no tool definitions to the context.

Source: https://code.claude.com/docs/en/costs
> **Prefer CLI tools when available**: Tools like `gh`, `aws`, `gcloud`, and `sentry-cli` are still more context-efficient than MCP servers because they don't add any per-tool listing. Claude can run CLI commands directly.

**How.** Use `gh pr view 123 --json body` rather than a GitHub MCP
server for occasional PR reads.

**When NOT to apply.** When no CLI exists, or the MCP server offers
something the CLI can't (auth flows, structured streaming).
