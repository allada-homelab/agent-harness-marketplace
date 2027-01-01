---
type: Best-Practice Rule
title: Each CLAUDE.md under 200 lines
description: Each `CLAUDE.md` under 200 lines; always-loaded files small in total.
tags: [context-budget, performance]
x-bp-when: claude-md
generated: {by: "process:rules-sweep", at: "2026-12-21T11:39:36.030254Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:36.030254Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
sources:
  - {id: "changelog-4570", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L4570"}
  - {id: "changelog-1445", resource: "https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L1445"}
---

**What.** Keep each `CLAUDE.md` under 200 lines, and keep the files that
load together in every session small in total.

**Why.** Always-loaded files are paid for on every turn and dilute each
other. Two symptoms point here: Claude ignores a rule that exists (the
file is usually too long), or asks a question the file already answers
(the phrasing is ambiguous). Two costs are concrete: a nested `CLAUDE.md`
over Claude Code's size limit loads only its start, so rules near its end
never reach Claude (2.1.309+), and when instruction files take more of the
context than anything else, autocompaction thrashes and the "Autocompact is
thrashing" error names them (2.1.335+).

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L4570
> Fixed sessions compacting repeatedly after reading files under a very large nested CLAUDE.md; a nested CLAUDE.md over the size limit now loads only its start

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md#L1445
> Improved the "Autocompact is thrashing" error to name instruction files such as CLAUDE.md when they take up more of the context than anything else

**How.** Measure every memory file, not only the root one, with
`find . -name CLAUDE.md -not -path './node_modules/*' -exec wc -l {} +`;
move procedures to skills
([CC-014](../mechanism/CC-014--long-procedures-as-skills.md)), scoped guidance to path-scoped rules
([CC-025](../rules/CC-025--rule-paths-scoping.md)), and reference material out
([CC-021](CC-021--claude-md-as-index.md)) until it fits.

**When NOT to apply.** Never exceed 200 lines in a root `CLAUDE.md` — a
shorter file is strictly better once it covers the non-obvious facts.
