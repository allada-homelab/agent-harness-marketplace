---
type: Best-Practice Rule
title: Each CLAUDE.md under 200 lines
description: Each `CLAUDE.md` under 200 lines; always-loaded files small in total.
tags: [context-budget, performance]
x-bp-when: claude-md
---

**What.** Keep each `CLAUDE.md` under 200 lines, and keep the files that
load together in every session small in total.

**Why.** Always-loaded files are paid for on every turn and dilute each
other. Two symptoms point here: Claude ignores a rule that exists (the
file is usually too long), or asks a question the file already answers
(the phrasing is ambiguous).

**How.** Measure with `wc -l CLAUDE.md`; move procedures to skills
([CC-014](../mechanism/CC-014--long-procedures-as-skills.md)), scoped guidance to path-scoped rules
([CC-025](../rules/CC-025--rule-paths-scoping.md)), and reference material out
([CC-021](CC-021--claude-md-as-index.md)) until it fits.

**When NOT to apply.** Never exceed 200 lines in a root `CLAUDE.md` — a
shorter file is strictly better once it covers the non-obvious facts.
