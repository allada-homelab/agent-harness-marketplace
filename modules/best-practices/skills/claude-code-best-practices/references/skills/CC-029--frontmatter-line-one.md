---
type: Best-Practice Rule
title: Frontmatter on line 1, and it parses
description: Frontmatter starts on line 1 and parses; malformed YAML silently disables auto-invocation.
tags: [schema, error-handling]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:38.817722Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:32.978402Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:38.817722Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** The opening `---` is on line 1 of `SKILL.md`, and the YAML
between the fences parses.

**Why.** Malformed frontmatter doesn't fail loudly: the skill loads with
empty metadata, so `/skill-name` still works but Claude can never match a
task against its description — it never auto-triggers.

Source: https://code.claude.com/docs/en/skills#frontmatter-reference
> Claude Code reads the frontmatter only when the opening `---` is the file's first line.

Source: https://code.claude.com/docs/en/skills#skill-not-triggering
> If the frontmatter YAML is malformed, Claude Code loads the skill body with empty metadata, so `/skill-name` still works but Claude can't match against your `description`.

**How.** Run `claude plugin validate <skill-dir>`; it reports `SKILL.md`
files whose frontmatter doesn't parse. Quote values containing `: ` or
starting with `[`, `{`, `*` or `&`.

**When NOT to apply.** Never — unparseable frontmatter silently breaks skill
discovery and auto-triggering.
