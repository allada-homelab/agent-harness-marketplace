---
type: Best-Practice Rule
title: Say what to preserve through compaction
description: Tell Claude what to preserve when the conversation compacts.
tags: [context-budget, memory]
x-bp-when: claude-md
---

**What.** Add a line telling Claude what to keep when the conversation is
summarized.

**Why.** Compaction summarizes the conversation history; without
guidance, the summary can drop the details a long task depends on (which
files changed, how to run the tests).

**How.**

```markdown
When compacting, preserve the list of modified files and the test commands.
```

**When NOT to apply.** Projects whose sessions are short and rarely
compact can skip it.
