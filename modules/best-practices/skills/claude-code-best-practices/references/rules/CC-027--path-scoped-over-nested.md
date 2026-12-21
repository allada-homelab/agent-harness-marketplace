---
type: Best-Practice Rule
title: Path-scoped rule over nested CLAUDE.md for cross-cutting concerns
description: A cross-cutting concern is one path-scoped rule, not copies in several nested `CLAUDE.md` files.
tags: [context-budget, monorepo]
x-bp-when: rules
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:39.797475Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.797475Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** For a concern that appears in several directories ("migrations
are append-only"), use one path-scoped rule with several globs instead of
copies in each directory's `CLAUDE.md`.

**Why.** Copies drift apart; a single rule has one place to change, and
its globs say exactly where it applies.

Source: https://code.claude.com/docs/en/large-codebases#choose-between-per-directory-claude-md-and-path-scoped-rules
> You want all conventions in one place, or the same rule applies to many scattered paths

**How.**

```markdown
---
paths: ["services/*/migrations/**"]
---
Migrations are append-only; create a new file rather than editing an applied one.
```

**When NOT to apply.** Guidance specific to one directory belongs in that
directory's `CLAUDE.md`.
