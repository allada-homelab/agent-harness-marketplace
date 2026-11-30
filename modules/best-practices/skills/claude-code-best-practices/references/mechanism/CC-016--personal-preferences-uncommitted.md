---
type: Best-Practice Rule
title: Personal preferences stay out of committed files
description: Personal preferences stay out of committed project files.
tags: [configuration, dev-environment]
---

**What.** Preferences of one developer (tone, editor habits, personal
shortcuts) go in the user-level `CLAUDE.md` or `CLAUDE.local.md`, not in a
committed project file.

**Why.** A committed file applies to everyone on the project; one
person's preference becomes everyone's instruction, and can conflict with
theirs ([CC-009](../instructions/CC-009--no-contradicting-instructions.md)).

**How.** Move "I prefer terse answers" from `CLAUDE.md` to
`~/.claude/CLAUDE.md` or `CLAUDE.local.md`.

**When NOT to apply.** Team-agreed conventions belong in the committed
file even if one person proposed them.
