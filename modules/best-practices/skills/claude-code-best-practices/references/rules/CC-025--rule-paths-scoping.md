---
type: Best-Practice Rule
title: Scope rules with `paths:`
description: Scope rules with `paths:`; an unscoped rule loads in every session like `CLAUDE.md`.
tags: [context-budget, configuration]
x-bp-when: rules
---

**What.** A rule that applies to a subset of files has `paths:`
frontmatter listing globs.

**Why.** An unscoped rule loads at launch in every session, which makes
it mechanically the same as putting it in `CLAUDE.md` — it pays the
always-loaded cost for guidance most sessions don't need.

**How.**

```markdown
---
paths: ["src/api/**/*.ts"]
---
Handlers validate input with the shared zod schemas in src/api/schemas.
```

**When NOT to apply.** A rule that must hold in every session, or must
survive compaction, is deliberately unscoped ([CC-028](CC-028--rules-surviving-compaction.md)).
