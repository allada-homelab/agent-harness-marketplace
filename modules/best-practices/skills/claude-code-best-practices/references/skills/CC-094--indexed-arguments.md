---
type: Best-Practice Rule
title: Use `$ARGUMENTS[N]` for the tenth and later arguments and for placeholders that follow letters
description: In skills and commands, write the tenth and later arguments, and any placeholder directly after capital letters, as `$ARGUMENTS[N]`.
tags: [configuration, compatibility]
x-bp-when: skills
x-bp-requires: claude-code>=2.1.347
generated: {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:17.101046Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** Write the tenth and later arguments, and any placeholder that
directly follows capital letters (`ID$1`), as `$ARGUMENTS[N]` (or declare
named `arguments`). Bare `$N` is a single digit and stays literal after one
or two capitals; a literal amount such as `$20` is no longer replaced.

**Why.** The failure is silent. `$10` expands as argument 1 followed by a
literal `0`, and `PR$1` is no longer substituted, so the skill runs with a
wrong or empty value and nothing reports it.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Fixed prices such as `$20` in skills and commands being overwritten by arguments; `$N` is now one digit, so use `$ARGUMENTS[10]` for later ones (anthropics/claude-code#87109)

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Changed a `$N` written after one or two capitals, such as `ID$1`, to stay as written in skills and commands; use `$ARGUMENTS[1]` instead

The expanded prompt appears only once a run reaches the model, so this
was not observed live; it rests on the changelog (lines 492 and 533,
2.1.347).

**How.** Find affected placeholders in `SKILL.md` and command files:

```sh
grep -rnE '\$[0-9]{2}|[A-Z]{1,2}\$[0-9]' .claude/skills .claude/commands
```

Replace each hit with `$ARGUMENTS[N]`, which counts from zero (`$ARGUMENTS[9]` is
the tenth argument), or with a named argument.

Source: https://code.claude.com/docs/en/skills
> | `$ARGUMENTS[N]` | Access a specific argument by 0-based index, such as `$ARGUMENTS[0]` for the first argument. |

**When NOT to apply.** A `$` followed by digits that is meant literally
(a price), which now stays as written on 2.1.347 and later.
