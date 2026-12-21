---
type: Best-Practice Rule
title: Review subagents report correctness gaps, not style
description: Review subagents report correctness and requirement gaps, not style.
tags: [code-review]
x-bp-when: subagents
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:35.897305Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:35.897305Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** A review subagent is told to report only correctness bugs or
requirement gaps, not style.

**Why.** A reviewer asked to find problems always finds some; without
this scope the real defects are buried under preferences, and the parent
spends turns on changes that don't matter.

Source: https://code.claude.com/docs/en/best-practices
> use a subagent to review the rate limiter diff against SPEC.md, check every requirement is implemented and the listed edge cases have tests, report gaps that affect correctness and skip style

**How.**

```markdown
Report only bugs and unmet requirements, each with a concrete failure. Skip style.
```

**When NOT to apply.** A dedicated style reviewer, by design.
