---
type: Best-Practice Rule
title: Choose the mechanism by when it loads
description: Choose `CLAUDE.md`, rule, skill, subagent, hook, output style or plugin by when it needs to load.
tags: [context-budget, configuration]
---

**What.** Put each instruction in the mechanism whose loading matches
how often it is needed:

| Need | Mechanism | Loads |
|---|---|---|
| Facts and conventions every session needs | Project-root `CLAUDE.md` or an unscoped rule | Every session; re-injected after compaction |
| Guidance for some directories or file types | `.claude/rules/` with `paths:` ([CC-025](../rules/CC-025--rule-paths-scoping.md)), or a subdirectory `CLAUDE.md` ([CC-022](../claude-md/CC-022--nested-claude-md-loading.md)) | When matching files are touched; summarized away at compaction until touched again |
| Procedures, runbooks, reference docs | Skill ([CC-014](CC-014--long-procedures-as-skills.md), [CC-021](../claude-md/CC-021--claude-md-as-index.md)) | Description every session; body when invoked |
| A side task that would flood the context | Subagent | Isolated context; only the final message returns |
| Must happen every time, or must never happen | Hook or permission rule (managed settings org-wide) | Outside the context |
| Role, tone or format for the whole session | Output style or `--append-system-prompt` | System prompt |
| The same setup in another repo, or shared | Plugin | Wherever enabled |

**Why.** The wrong mechanism costs either context (always-loaded content
needed once a month) or reliability (a must-happen step left to the
model's discretion). `CC-012..CC-018` cover the common misplacements.

**How.** Read the table top to bottom and take the first row that fits.

**When NOT to apply.** Never as a principle — matching loading frequency is
always worth doing; when two rows fit equally, pick the one that loads less
often.
