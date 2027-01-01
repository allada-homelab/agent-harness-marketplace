---
type: Best-Practice Rule
title: Specific enough to test
description: "Specific enough to test: name the exact command, file, path or threshold."
tags: [prompting, testing]
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:48.211529Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:38.264737Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:48.211529Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Name the exact command, file, path, threshold or tool, so a
reader can check whether the instruction was followed.

**Why.** "Keep functions small" or "test your changes" can't be checked
and gets interpreted differently on every run. "Run `make check`; it must
exit 0" can.

Source: https://code.claude.com/docs/en/memory#write-effective-instructions
> Write instructions that are concrete enough to verify:

Source: https://code.claude.com/docs/en/memory#write-effective-instructions
> "Run `npm test` before committing" instead of "Test your changes"

**How.**

```markdown
Bad:  Make sure the tests pass.
Good: Before committing, run `pnpm test --filter api`; it must exit 0.
```

**When NOT to apply.** Judgment calls (code review taste, naming) can stay
heuristic — see [CC-040](../skills/CC-040--freedom-matches-risk.md).
