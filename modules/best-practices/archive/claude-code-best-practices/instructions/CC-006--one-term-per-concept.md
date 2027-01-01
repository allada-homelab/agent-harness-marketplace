---
type: Best-Practice Rule
title: One term per concept
description: One term per concept, within a file and across files that load together.
tags: [prompting, documentation]
---

**What.** Use one word for each concept throughout a file and across the
files that load with it.

**Why.** Mixing "endpoint", "route" and "URL" for the same thing makes
Claude wonder whether they differ, and an instruction written with one
synonym may not be connected to a rule written with another.

**How.**

```text
Good: endpoint … endpoint … endpoint
Bad:  endpoint … route … URL … path
```

**When NOT to apply.** When the codebase or domain has a fixed term, use
that term.
