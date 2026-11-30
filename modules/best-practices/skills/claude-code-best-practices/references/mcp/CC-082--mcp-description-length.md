---
type: Best-Practice Rule
title: "Server instructions and tool descriptions: short, critical text first"
description: "MCP server authors: keep server instructions and tool descriptions short with critical text first; Claude Code cuts them at 4,096 characters (16,384 via tool search)."
tags: [context-budget, documentation]
x-bp-when: mcp-author
---

**What.** If you write an MCP server, keep its server instructions and each
tool description short and put the decisive text at the start. Claude Code
cuts server instructions and the description of a tool that loads upfront
at 4,096 characters, and the description of a tool loaded through tool
search at 16,384.

**Why.** Claude sees only the text before the cut; a "never call X without
Y" rule at character 5,000 simply isn't there. Tool search also matches the
query against the first 4,096 characters of a description, so the words
Claude would search for belong at the start too. Before v2.1.296 the
upfront limit was 2,048 characters, so a long description that was
truncated on an older client is cut even earlier there.

**How.** Lead with the task category and when to reach for the tool, then
parameters, then edge cases. Measure with `wc -c` on the instructions
string. A user who must see more can raise both limits with
`CLAUDE_CODE_MAX_MCP_DESCRIPTION_LENGTH` (v2.1.280+), but don't rely on it
for people who install your server.

```json
{ "env": { "CLAUDE_CODE_MAX_MCP_DESCRIPTION_LENGTH": "8192" } }
```

Cite: [Tool search for MCP server authors](https://code.claude.com/docs/en/mcp#tool-search-for-mcp-server-authors).

**When NOT to apply.** Servers hosted by Anthropic at `api.anthropic.com`:
their descriptions reach Claude in full. A server whose text already fits
in a few hundred characters needs nothing.
