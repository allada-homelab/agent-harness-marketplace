---
type: Best-Practice Rule
title: No time-sensitive statements
description: No time-conditional statements outside an explicit legacy section.
tags: [documentation, deprecation]
---

**What.** No instruction branches on a date ("before August 2025, use
…") unless it sits in an explicit legacy or "old patterns" section.

**Why.** Instruction files outlive the moment they were written, and the
model cannot reliably relate today's date to the cutoff. A date condition
turns wrong silently when the date passes.

**How.**

```markdown
## Current method
Use the v2 endpoint.

## Old patterns
<details><summary>v1 endpoint (deprecated 2025-08)</summary>…</details>
```

**When NOT to apply.** A dated record of when something changed is fine;
an instruction that branches on the date is not.
