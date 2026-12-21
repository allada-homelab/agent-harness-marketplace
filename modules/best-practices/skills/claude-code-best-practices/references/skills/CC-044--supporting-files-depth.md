---
type: Best-Practice Rule
title: Supporting files one level deep, signposted
description: Supporting files linked one level deep with what and when; tables of contents over 100 lines.
tags: [documentation, context-budget]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:40.260075Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:34.479450Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:40.260075Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Link every supporting file directly from `SKILL.md`, saying
what it contains and when to read it. Reference files over 100 lines
start with a table of contents. Use descriptive file names and forward
slashes.

**Why.** Files reached only through another file tend to be
partially read; an unsignposted file is never opened; a table of contents
shows the full scope even on a partial read.

Source: https://code.claude.com/docs/en/skills#add-supporting-files
> Reference supporting files from `SKILL.md` so Claude knows what each file contains and when to load it:

**How.**

```markdown
- `./references/schema.md` — table definitions; read before writing any query.
```

**When NOT to apply.** Never — unlinked or deeply nested supporting files
are routinely missed by the model during task execution.
