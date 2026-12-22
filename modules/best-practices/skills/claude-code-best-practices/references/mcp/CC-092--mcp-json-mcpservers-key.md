---
type: Best-Practice Rule
title: A committed .mcp.json lists its servers under a top-level `mcpServers` key
description: Put every server of a committed `.mcp.json` under a top-level `mcpServers` object; any other shape loads no servers.
tags: [configuration, environment-variables]
x-bp-when: mcp
generated: {by: "process:rules-sweep", at: "2026-12-21T11:39:41.841160Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:36.354493Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:41.841160Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
sources:
  - {id: "changelog-2908", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L2908"}
  - {id: "changelog-10187", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L10187"}
---

**What.** A committed `.mcp.json` (and a plugin's `.mcp.json`) lists its
servers under a top-level `mcpServers` object, never under VS Code's
`servers` key and never as a bare top-level map of server names.

**Why.** Such a file loads no servers, and the failure is quiet: teammates
just lack the tools. Since 2.1.327 `claude mcp add --scope project` also
refuses to write to a file that lists servers at the top level, rather than
overwrite it.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L2908
> Changed `claude mcp add --scope project` to stop, instead of overwriting the file, when `.mcp.json` lists its servers at the top level with no `mcpServers` key

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L10187
> Fixed `claude mcp list` silently reporting no servers when `.mcp.json` can't be parsed (e.g. using VS Code's `"servers"` key instead of `"mcpServers"`) — now shows configuration errors

**How.** Open the file and check the servers sit under `mcpServers`
(see [CC-079](CC-079--mcp-json-env-expansion.md) for an example). Run
`claude mcp list` in the repo: a wrong shape prints "No MCP servers
configured" followed by a `[Has errors] Project config (shared via .mcp.json)`
block. Observed on Claude Code 2.1.353 for both `{"demo":{"command":"true"}}`
(`mcpServers: Invalid input: expected record, received undefined`) and
`{"servers":{...}}`; `claude mcp add --scope project other -- true` against
the bare map exited 1 with "Can't add to .mcp.json: it lists servers at the
top level" and left the file unchanged.

**When NOT to apply.** A repo with no `.mcp.json`. An intentionally empty
file should still say `{"mcpServers": {}}`.
