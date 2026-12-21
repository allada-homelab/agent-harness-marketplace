---
type: Best-Practice Rule
title: Name .mcp.json servers by their exact key, as an array, in enabledMcpjsonServers / disabledMcpjsonServers
description: List `.mcp.json` servers in `enabledMcpjsonServers` / `disabledMcpjsonServers` as an array of their exact keys, matching case and separators.
tags: [configuration, permissions]
x-bp-when: mcp
generated: {by: "process:rules-sweep", at: "2026-12-21T11:39:36.567176Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:36.567176Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
sources:
  - {id: "changelog-3687", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L3687"}
  - {id: "changelog-5085", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L5085"}
---

**What.** `enabledMcpjsonServers` and `disabledMcpjsonServers` in committed
settings are arrays whose entries match the `.mcp.json` server keys exactly,
including case and separators.

**Why.** Since 2.1.323 project server approvals match the server's exact name,
so an entry spelled differently no longer approves the server: team and
headless sessions stall on "Pending approval" or run without it. A plain
string instead of an array once made Claude Code ignore the whole settings
file (fixed in 2.1.299), so write an array even for one
server.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L3687
> Changed project (`.mcp.json`) MCP server approvals to match the server's exact name; an approval entry written in another spelling now asks again

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L5085
> Fixed a settings file being ignored when `enabledMcpjsonServers` or `disabledMcpjsonServers` held a single server name (letters, digits, - or _) as a plain string

**How.** Diff the two lists against the keys under `mcpServers` in
`.mcp.json`. `claude mcp list` shows "⏸ Pending approval" for a server whose
entry does not match. Observed on Claude Code 2.1.353 in a trusted project with
the key `Demo`: `["demo"]` left it "Pending approval"; `["Demo"]` approved it
and Claude Code tried to start it. Separator variants and the plain-string
case were not re-tested.

**When NOT to apply.** A repo that does not pre-approve project servers in
committed settings (each developer approves them interactively).
