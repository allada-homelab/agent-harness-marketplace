---
type: Best-Practice Rule
title: Pair an MCP server with a skill
description: Pair each MCP server with a skill that teaches how to use it.
tags: [documentation, context-budget]
x-bp-when: mcp
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:44.330393Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:31.566420Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:44.330393Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Pair each MCP server you rely on with a skill that teaches how
to use it: schemas, conventions, query patterns.

**Why.** Tool definitions say what a tool accepts, not how your data is
shaped; without that, Claude guesses table names and filters.

Source: https://code.claude.com/docs/en/features-overview
> MCP provides the connection; a skill teaches Claude how to use it well

**How.** A `querying-warehouse` skill with the schema in a reference file,
beside the warehouse MCP server.

**When NOT to apply.** Simple servers whose tool descriptions are
self-explanatory.
