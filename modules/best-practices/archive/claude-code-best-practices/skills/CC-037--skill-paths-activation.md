---
type: Best-Practice Rule
title: "`paths:` limits auto-activation"
description: "`paths:` limits a skill's auto-activation to matching files."
tags: [context-budget, configuration]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:39.856393Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:34.043562Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.856393Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** A skill relevant only to some files sets `paths:` globs.

**Why.** With `paths` set, Claude loads the skill automatically only when
working with matching files, which avoids mis-triggering elsewhere.

Source: https://code.claude.com/docs/en/skills#frontmatter-reference
> Glob patterns for the files that activate this skill

**How.**

```yaml
paths: ["**/*.tf"]
```

**When NOT to apply.** Skills triggered by the user's intent rather than
by file type.
