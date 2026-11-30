---
type: Best-Practice Rule
title: Repeated format instructions are an output style
description: Repeated "be shorter" or format instructions become an output style.
tags: [prompting, configuration]
---

**What.** "Be shorter" or "use this format" instructions repeated across
files or turns become an output style.

**Why.** An output style sets response format at the system-prompt level
for the whole session; the same instruction scattered through `CLAUDE.md`
and skills competes with everything else and is followed inconsistently.

**How.** Create an output style with the format rules
([CC-066](../output-styles/CC-066--keep-coding-instructions.md)), and delete the scattered copies.

**When NOT to apply.** A format rule specific to one task belongs in that
task's skill.
