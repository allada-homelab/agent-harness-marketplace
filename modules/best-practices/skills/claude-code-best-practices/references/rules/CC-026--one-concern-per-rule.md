---
type: Best-Practice Rule
title: One concern per rule file
description: One short concern per rule file.
tags: [documentation, context-budget]
x-bp-when: rules
---

**What.** Keep each rule file short and about one concern.

**Why.** A rule file loads as a unit; bundling unrelated concerns loads
all of them whenever one applies, and makes the `paths:` scope too broad
for most of its content.

**How.** Split `backend.md` into `migrations.md` (scoped to the
migrations directory) and `api-handlers.md` (scoped to the handlers).

**When NOT to apply.** Closely related guidance with the same scope can
share a file.
