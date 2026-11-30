---
type: Best-Practice Rule
title: Supporting files one level deep, signposted
description: Supporting files linked one level deep with what and when; tables of contents over 100 lines.
tags: [documentation, context-budget]
x-bp-when: skills
---

**What.** Link every supporting file directly from `SKILL.md`, saying
what it contains and when to read it. Reference files over 100 lines
start with a table of contents. Use descriptive file names and forward
slashes.

**Why.** Files reached only through another file tend to be
partially read; an unsignposted file is never opened; a table of contents
shows the full scope even on a partial read.

**How.**

```markdown
- `./references/schema.md` — table definitions; read before writing any query.
```

**When NOT to apply.** Never — unlinked or deeply nested supporting files
are routinely missed by the model during task execution.
