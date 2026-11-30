---
type: Best-Practice Rule
title: Fully qualified MCP tool names
description: Name MCP tools by their fully qualified `mcp__<server>__<tool>` names.
tags: [configuration]
x-bp-when: skills
---

**What.** Name MCP tools by their fully qualified `mcp__<server>__<tool>`
names in prompts, skills, and `allowed-tools` / permission rules.

**Why.** With several servers connected, a bare tool name (`create_issue`,
`query`) is ambiguous or fails to match permission patterns, silently
denying or misrouting the call.

**How.**

```yaml
allowed-tools:
  - Read
  - mcp__github__create_issue
  - mcp__warehouse__run_query
```

In prose, write the exact `mcp__<server>__<tool>` spelling (e.g., "Call
`mcp__github__create_issue` to open the ticket").

**When NOT to apply.** Never — bare MCP tool names break permission matching
and collide whenever multiple servers expose similarly named tools.
