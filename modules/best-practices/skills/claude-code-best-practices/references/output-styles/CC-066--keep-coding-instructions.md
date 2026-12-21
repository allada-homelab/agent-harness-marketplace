---
type: Best-Practice Rule
title: Custom output styles keep coding instructions deliberately
description: "A custom output style drops the coding instructions unless it sets `keep-coding-instructions: true`."
tags: [prompting, configuration]
x-bp-when: output-styles
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:32.329049Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:32.329049Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** A custom output style for coding work sets
`keep-coding-instructions: true`. Check the built-in styles before writing
a custom one.

**Why.** A custom output style replaces Claude Code's default
software-engineering instructions — scoping changes, comments, security,
running tests — unless it sets `keep-coding-instructions: true`. A style
written only to change tone silently removes all of that.

Source: https://code.claude.com/docs/en/output-styles#how-output-styles-work
> custom output styles leave out Claude Code's section of built-in software engineering instructions, such as how to scope changes, write comments, and verify work, unless `keep-coding-instructions` is set to `true`.

**How.**

```markdown
---
name: terse
description: Short answers
keep-coding-instructions: true
---
Answer in at most three sentences unless asked for more.
```

**When NOT to apply.** A style for non-coding work (writing, research)
can drop them on purpose.
