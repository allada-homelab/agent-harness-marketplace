---
type: Best-Practice Rule
title: Body short, most important instructions first
description: Body under 500 lines with the most important instructions first; compaction keeps only the first 5,000 tokens.
tags: [context-budget, documentation]
x-bp-when: skills
---

**What.** Keep the `SKILL.md` body under 500 lines — much shorter is
better — and put the most important instructions near the top.

**Why.** A loaded body stays in context for every later turn. After
compaction Claude Code re-injects only the first 5,000 tokens of each
invoked skill, within a 25,000-token budget shared by all re-attached
skills (oldest dropped first), so instructions at the end of a long body
are the first to disappear.

**How.** `wc -l SKILL.md`; move detail to supporting files
([CC-044](CC-044--supporting-files-depth.md)).

**When NOT to apply.** Never — overflowing `SKILL.md` wastes context tokens
and causes critical late instructions to be truncated at compaction.
