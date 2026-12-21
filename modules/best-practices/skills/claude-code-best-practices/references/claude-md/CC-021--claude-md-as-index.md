---
type: Best-Practice Rule
title: CLAUDE.md is an index; reference docs and `@path` imports don't save context
description: "`CLAUDE.md` is an index: keep API docs/schemas in skills or links, not inlined or `@path`-imported at launch."
tags: [context-budget, documentation]
x-bp-when: claude-md
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:38.864526Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:38.864526Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Treat `CLAUDE.md` as a concise index pointing to where details
live. Keep API docs, schemas, and long reference material out of `CLAUDE.md`
(move them into a skill's supporting files or link them on demand) rather
than using `@path` imports for occasional content.

**Why.** An `@path` import expands at launch alongside `CLAUDE.md`, so
splitting a large file into `@path` imports reorganizes it without reducing
the always-loaded token cost. Reference material needed occasionally crowds
out the instructions Claude needs on every turn.

Source: https://code.claude.com/docs/en/memory#import-additional-files
> Imported files are expanded and loaded into context alongside the CLAUDE.md that references them.

Source: https://code.claude.com/docs/en/memory#write-effective-instructions
> …don't reduce its context cost, because imported files load together with the CLAUDE.md that imports them.

**How.**

Good — loads on demand when the task needs it:

```markdown
- Deployment runbook: use the `deploying` skill.
- Billing API schema: see the `billing-api` skill (`references/schema.md`).
```

Avoid — expands into every session at launch:

```markdown
@docs/deploy.md
@docs/billing-api-reference.md
```

**When NOT to apply.** `@path` is right for short content every single
session truly needs that lives in a shared file (such as `@AGENTS.md`, see
[CC-081](CC-081--agents-md-loading.md), or a compact shared team conventions file), and a few
lines of always-needed reference (e.g. a local dev port) can stay inline.
