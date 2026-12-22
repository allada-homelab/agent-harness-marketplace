---
type: Best-Practice Rule
title: Fully qualified MCP tool names
description: Name MCP tools by their fully qualified `mcp__<server>__<tool>` names.
tags: [configuration]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:16.952925Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** Name MCP tools by their fully qualified `mcp__<server>__<tool>`
names in prompts, skills, agent `tools:` / `disallowedTools:` lists, and
`allowed-tools` / permission rules.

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

To grant every tool of one server, write `mcp__<server>__*` with the
server's whole normalized name. A prefix no longer reaches a longer
server name: in an agent `tools:` list, `mcp__a__*` does not cover a server
named `a__b` (list it as `mcp__a__b__*`), and the allow rule `mcp__a` no
longer allows `a__b`.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Changed agent `tools:` lists to take only the named MCP server's tools; list a server whose name contains `__` as `mcp__<whole name>__*`

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Changed MCP allow rules to reach only the server they name: `mcp__a` no longer allows a server named `a__b` or `a_`; write `mcp__<server>__*` with the server's whole normalized name

Per-agent granted tools could not be observed without a model call, so
this behavior rests on the changelog (`CHANGELOG.md` lines 5188-5189,
2.1.299).

In prose, write the exact `mcp__<server>__<tool>` spelling (e.g., "Call
`mcp__github__create_issue` to open the ticket").

**When NOT to apply.** Never — bare MCP tool names break permission matching
and collide whenever multiple servers expose similarly named tools.
