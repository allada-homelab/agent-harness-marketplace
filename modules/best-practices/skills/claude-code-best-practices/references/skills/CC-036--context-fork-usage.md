---
type: Best-Practice Rule
title: "`context: fork` only for self-contained tasks"
description: "`context: fork` only for self-contained task bodies; mind `background` and its narrower tools."
tags: [context-budget, configuration]
x-bp-when: skills
---

**What.** Use `context: fork` only on a skill whose body is an explicit,
self-contained task. `agent` picks the subagent type; set
`background: false` when the steps need tools a background fork lacks or
the result is needed in the same turn.

**Why.** The forked subagent doesn't see the conversation, so a body that
assumes context ("fix the bug we discussed") fails. `background` defaults
to `true`, background forks get a narrower tool set, and edits a
background fork makes fall outside checkpoints, so `/rewind` doesn't undo
them.

**How.**

```yaml
context: fork
agent: Explore
background: false
```

**When NOT to apply.** Reference skills and skills that depend on the
conversation run inline.
