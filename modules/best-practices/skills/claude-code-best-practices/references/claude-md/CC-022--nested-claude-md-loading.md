---
type: Best-Practice Rule
title: Know how nested CLAUDE.md files load
description: Subdirectory `CLAUDE.md` loads when its directory is touched; use `claudeMdExcludes` to skip unrelated areas in monorepos.
tags: [context-budget, monorepo]
x-bp-when: claude-md
---

**What.** A subdirectory `CLAUDE.md` loads on demand only after Claude
reads, writes, or edits a file inside that directory. In a monorepo, give
each team's area its own subdirectory `CLAUDE.md`, and let developers skip
areas they never touch with `claudeMdExcludes` in settings.

**Why.** Because a subdirectory `CLAUDE.md` is not present at session start
and is not re-injected after compaction until that directory is touched again
(see [CC-028](../rules/CC-028--rules-surviving-compaction.md)), putting a whole-session invariant in a
nested file lets it go missing before the first file access or mid-session.

**How.** Put single-directory conventions in `services/billing/CLAUDE.md`
(or use a path-scoped rule for cross-cutting globs, [CC-027](../rules/CC-027--path-scoped-over-nested.md)).
Put repo-wide invariants that must survive compaction in the root `CLAUDE.md`
or an unscoped rule ([CC-028](../rules/CC-028--rules-surviving-compaction.md)).

**When NOT to apply.** Single-package repos usually need only the root
`CLAUDE.md`.
