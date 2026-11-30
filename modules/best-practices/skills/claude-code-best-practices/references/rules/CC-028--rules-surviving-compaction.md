---
type: Best-Practice Rule
title: Only unscoped rules and root CLAUDE.md survive compaction
description: Only unscoped rules and the project-root `CLAUDE.md` are re-injected after compaction; scoped rules and nested `CLAUDE.md` reload on touch.
tags: [context-budget, memory]
x-bp-when: rules
---

**What.** A constraint that must hold for the whole session lives in an
unscoped rule or the project-root `CLAUDE.md`. Both path-scoped rules
(`paths:`) and subdirectory `CLAUDE.md` files ([CC-022](../claude-md/CC-022--nested-claude-md-loading.md))
reload after compaction only when a matching file or directory is touched
again.

**Why.** Claude Code re-injects the project-root `CLAUDE.md` and unscoped
rules from disk after compaction, whereas path-scoped rules and nested
`CLAUDE.md` files enter message history on demand and are summarized away
with it. A scoped constraint that must always apply can silently vanish
for the remainder of a long session.

**How.** If a scoped rule or nested instruction must persist across
compaction, drop its `paths:` frontmatter or move it to the project-root
`CLAUDE.md` — weighing that against its every-session token cost
([CC-025](CC-025--rule-paths-scoping.md), [CC-019](../claude-md/CC-019--claude-md-size-limit.md)).

**When NOT to apply.** Guidance that only matters while actively editing
the matching files can stay scoped; it reloads automatically as soon as
those files are touched again.
