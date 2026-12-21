---
type: Best-Practice Rule
title: Say what to preserve through compaction
description: Tell Claude what to preserve when the conversation compacts.
tags: [context-budget, memory]
x-bp-when: claude-md
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:48.360908Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.008942Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:48.360908Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Add a line telling Claude what to keep when the conversation is
summarized.

**Why.** Compaction summarizes the conversation history; without
guidance, the summary can drop the details a long task depends on (which
files changed, how to run the tests).

Source: https://code.claude.com/docs/en/costs#manage-context-proactively
> You can also customize compaction behavior in your CLAUDE.md file at the root of your project:

Source: https://code.claude.com/docs/en/costs#manage-context-proactively
> When you are using compact, please focus on test output and code changes

**How.**

```markdown
When compacting, preserve the list of modified files and the test commands.
```

**When NOT to apply.** Projects whose sessions are short and rarely
compact can skip it.
