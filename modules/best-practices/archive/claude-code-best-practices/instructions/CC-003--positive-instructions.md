---
type: Best-Practice Rule
title: Say what to do, not only what to avoid
description: Say what to do, not only what to avoid — especially for output format.
tags: [prompting]
---

**What.** Pair every prohibition with the expected behavior, especially
for output format.

**Why.** "Don't use markdown" leaves the model to guess what to produce
instead, and the guesses vary between runs. "Write flowing prose
paragraphs" names the target directly.

**How.**

```markdown
Bad:  Do not use bullet points.
Good: Answer in two or three short prose paragraphs.
```

**When NOT to apply.** A hard prohibition with no alternative (a
forbidden command) is enforced by a hook or permission rule, not prose
([CC-013](../mechanism/CC-013--never-is-deny-or-hook.md)).
