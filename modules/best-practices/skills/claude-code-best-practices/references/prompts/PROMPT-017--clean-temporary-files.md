---
type: Best-Practice Rule
title: Clean up temporary files
description: Clean up temporary files.
tags: [filesystem, prompting]
x-bp-when: api-prompts
---

**What.** Tell the model to remove temporary files it created by the end
of the task.

**Why.** Agents create scratch scripts and test files to iterate; left
behind, they end up committed.

**How.**

```text
If you create temporary files or scripts, delete them before finishing.
```

**When NOT to apply.** Never leave agent-created scratch files behind —
untracked temporary scripts pollute diffs and routinely slip into commits.
