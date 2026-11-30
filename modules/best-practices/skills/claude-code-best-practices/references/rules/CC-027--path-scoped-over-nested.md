---
type: Best-Practice Rule
title: Path-scoped rule over nested CLAUDE.md for cross-cutting concerns
description: A cross-cutting concern is one path-scoped rule, not copies in several nested `CLAUDE.md` files.
tags: [context-budget, monorepo]
x-bp-when: rules
---

**What.** For a concern that appears in several directories ("migrations
are append-only"), use one path-scoped rule with several globs instead of
copies in each directory's `CLAUDE.md`.

**Why.** Copies drift apart; a single rule has one place to change, and
its globs say exactly where it applies.

**How.**

```markdown
---
paths: ["services/*/migrations/**"]
---
Migrations are append-only; create a new file rather than editing an applied one.
```

**When NOT to apply.** Guidance specific to one directory belongs in that
directory's `CLAUDE.md` ([CC-022](../claude-md/CC-022--nested-claude-md-loading.md)).
