---
type: Best-Practice Rule
title: Pair an MCP server with a skill
description: Pair each MCP server with a skill that teaches how to use it.
tags: [documentation, context-budget]
x-bp-when: mcp
---

**What.** Pair each MCP server you rely on with a skill that teaches how
to use it: schemas, conventions, query patterns.

**Why.** Tool definitions say what a tool accepts, not how your data is
shaped; without that, Claude guesses table names and filters.

**How.** A `querying-warehouse` skill with the schema in a reference file,
beside the warehouse MCP server.

**When NOT to apply.** Simple servers whose tool descriptions are
self-explanatory.
