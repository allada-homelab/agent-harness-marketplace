---
type: Best-Practice Rule
title: Use `${VAR}` in `.mcp.json` and know scope override order
description: Use `${VAR}` expansion for secrets in committed `.mcp.json` and remember MCP scopes override rather than merge.
tags: [secrets, environment-variables, configuration]
x-bp-when: mcp
generated: {by: "process:rules-sweep", at: "2026-12-21T11:39:36.459065Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:36.459065Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
sources:
  - {id: "changelog-2778", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L2778"}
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

In setup docs and scripts that add a server needing a token, pipe the server
JSON to `claude mcp add-json <name> -` (stdin, 2.1.327+) instead of putting a
literal token on the `claude mcp add` command line, where it lands in shell
history and the process list. Claude Code refuses the stdin form inside a
Claude Code session, so run it from a normal terminal. Observed on Claude Code
2.1.353: outside a session it printed "Added stdio MCP server demo2 to local
config"; inside one it printed "Reading the JSON from stdin is refused inside a
Claude Code session". That the token stays out of history and the process list
follows from the design and was not measured.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L2778
> Added `claude mcp add-json <name> -` to read the server's JSON from stdin, so tokens can stay off the command line; not available inside a Claude Code session

**When NOT to apply.** Never commit raw credentials in `.mcp.json` or assume
MCP server configs deep-merge across scopes — always use `${VAR}` expansion
and inspect higher-precedence scopes when an MCP server behaves unexpectedly.
