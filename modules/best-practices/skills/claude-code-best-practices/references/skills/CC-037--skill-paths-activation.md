---
type: Best-Practice Rule
title: "`paths:` limits auto-activation"
description: "`paths:` limits a skill's auto-activation to matching files."
tags: [context-budget, configuration]
x-bp-when: skills
---

**What.** A skill relevant only to some files sets `paths:` globs.

**Why.** With `paths` set, Claude loads the skill automatically only when
working with matching files, which avoids mis-triggering elsewhere.

**How.**

```yaml
paths: ["**/*.tf"]
```

**When NOT to apply.** Skills triggered by the user's intent rather than
by file type.
