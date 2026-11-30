---
type: Best-Practice Rule
title: Frontmatter on line 1, and it parses
description: Frontmatter starts on line 1 and parses; malformed YAML silently disables auto-invocation.
tags: [schema, error-handling]
x-bp-when: skills
---

**What.** The opening `---` is on line 1 of `SKILL.md`, and the YAML
between the fences parses.

**Why.** Malformed frontmatter doesn't fail loudly: the skill loads with
empty metadata, so `/skill-name` still works but Claude can never match a
task against its description — it never auto-triggers.

**How.** Run `claude plugin validate <skill-dir>`; it reports `SKILL.md`
files whose frontmatter doesn't parse. Quote values containing `: ` or
starting with `[`, `{`, `*` or `&`.

**When NOT to apply.** Never — unparseable frontmatter silently breaks skill
discovery and auto-triggering.
