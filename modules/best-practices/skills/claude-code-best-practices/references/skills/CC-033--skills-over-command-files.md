---
type: Best-Practice Rule
title: New work is a skill folder, not a command file
description: New commands are skill folders, not `.claude/commands/` files.
tags: [deprecation, compatibility]
x-bp-when: skills
---

**What.** Write new commands as skill folders (`.claude/skills/<name>/SKILL.md`)
rather than `.claude/commands/*.md`.

**Why.** Command files still work, but only a skill folder supports
supporting files and the full set of frontmatter fields.

**How.** Move `.claude/commands/deploy.md` to
`.claude/skills/deploy/SKILL.md` and add `disable-model-invocation: true`
([CC-034](CC-034--disable-model-invocation.md)).

**When NOT to apply.** Existing working command files don't need
migrating until they need a skill-only feature.
