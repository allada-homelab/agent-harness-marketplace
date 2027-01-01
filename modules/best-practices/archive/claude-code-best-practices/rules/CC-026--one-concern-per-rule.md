---
type: Best-Practice Rule
title: One concern per rule file
description: One short concern per rule file.
tags: [documentation, context-budget]
x-bp-when: rules
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:39.649362Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.649362Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Keep each rule file short and about one concern.

**Why.** A rule file loads as a unit; bundling unrelated concerns loads
all of them whenever one applies, and makes the `paths:` scope too broad
for most of its content.

Source: https://code.claude.com/docs/en/memory#organize-rules-with-claude/rules/
> you can organize instructions into multiple files using the `.claude/rules/` directory. This keeps instructions modular and easier for teams to maintain.

**How.** Split `backend.md` into `migrations.md` (scoped to the
migrations directory) and `api-handlers.md` (scoped to the handlers).

**When NOT to apply.** Closely related guidance with the same scope can
share a file.
