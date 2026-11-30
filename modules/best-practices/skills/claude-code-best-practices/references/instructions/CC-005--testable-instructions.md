---
type: Best-Practice Rule
title: Specific enough to test
description: "Specific enough to test: name the exact command, file, path or threshold."
tags: [prompting, testing]
---

**What.** Name the exact command, file, path, threshold or tool, so a
reader can check whether the instruction was followed.

**Why.** "Keep functions small" or "test your changes" can't be checked
and gets interpreted differently on every run. "Run `make check`; it must
exit 0" can.

**How.**

```markdown
Bad:  Make sure the tests pass.
Good: Before committing, run `pnpm test --filter api`; it must exit 0.
```

**When NOT to apply.** Judgment calls (code review taste, naming) can stay
heuristic — see [CC-040](../skills/CC-040--freedom-matches-risk.md).
