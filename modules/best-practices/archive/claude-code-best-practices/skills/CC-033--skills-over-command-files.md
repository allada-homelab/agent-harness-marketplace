---
type: Best-Practice Rule
title: New work is a skill folder, not a command file
description: New commands are skill folders, not `.claude/commands/` files.
tags: [deprecation, compatibility]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:53.436300Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:33.400851Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.262779Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:53.436300Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Write new commands as skill folders (`.claude/skills/<name>/SKILL.md`)
rather than `.claude/commands/*.md`.

**Why.** Command files still work, but only a skill folder supports
supporting files and the full set of frontmatter fields.

Source: https://code.claude.com/docs/en/skills#where-skills-live
> a Markdown file in `.claude/commands/` is the older format and still works. … Prefer a skill for new work

**How.** Move `.claude/commands/deploy.md` to
`.claude/skills/deploy/SKILL.md` and add `disable-model-invocation: true`
([CC-034](CC-034--disable-model-invocation.md)).

**When NOT to apply.** Existing working command files don't need
migrating until they need a skill-only feature.
