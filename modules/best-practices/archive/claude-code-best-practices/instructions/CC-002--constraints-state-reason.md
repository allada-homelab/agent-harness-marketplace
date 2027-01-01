---
type: Best-Practice Rule
title: Non-obvious constraints say why
description: Non-obvious constraints state their reason.
tags: [documentation, prompting]
---

**What.** Any constraint whose reason isn't obvious states the reason in
the same line.

**Why.** Claude generalizes from a stated reason to cases the rule didn't
name. "Never use ellipses because a text-to-speech engine reads this"
also stops "…" and other unpronounceable marks; a bare "NEVER use
ellipses" stops only the literal case, and gets argued away when it seems
to conflict with something else.

**How.**

```markdown
Migrations are append-only — deployed databases have already run the
old ones, so editing one forks production from every fresh checkout.
```

**When NOT to apply.** Self-explanatory constraints ("use the project's
formatter") need no reason.
