---
type: Best-Practice Rule
title: Use `${VAR}` in `.mcp.json` and know scope override order
description: Use `${VAR}` expansion for secrets in committed `.mcp.json` and remember MCP scopes override rather than merge.
tags: [secrets, environment-variables, configuration]
x-bp-when: mcp
---

**What.** Pass credentials to committed `.mcp.json` servers via `${VAR}`
environment-variable expansion (general secret hygiene and scanning live in
[CC-010](../instructions/CC-010--no-secrets-in-instructions.md),
[REPO-004](../../../repo-best-practices/references/hooks-and-bots/REPO-004--repo-secret-scanning.md),
and [REPO-024](../../../repo-best-practices/references/hooks-and-bots/REPO-024--env-files-gitignore.md)).
Know MCP scope precedence: **managed > local > project > user** (then plugin
servers and claude.ai connectors); entries with the same server name
**override** rather than merge across scopes.

**Why.** Hardcoded keys leak immediately when `.mcp.json` is committed, and
because MCP scopes replace rather than deep-merge, a same-named server in
local or user config silently drops env vars or args defined in the
project's `.mcp.json`.

**How.**

```json
{
  "mcpServers": {
    "warehouse": {
      "command": "warehouse-mcp",
      "env": { "WAREHOUSE_TOKEN": "${WAREHOUSE_TOKEN}" }
    }
  }
}
```

**When NOT to apply.** Never commit raw credentials in `.mcp.json` or assume
MCP server configs deep-merge across scopes — always use `${VAR}` expansion
and inspect higher-precedence scopes when an MCP server behaves unexpectedly.
