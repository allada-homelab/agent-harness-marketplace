---
type: Best-Practice Rule
title: Emphasis is rare
description: Emphasis (`IMPORTANT`, `MUST`) on at most one or two lines per file; aggressive wording over-triggers on current models.
tags: [prompting]
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:38.115547Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:38.115547Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Use `IMPORTANT`, `MUST`, or ALL-CAPS on at most one or two lines per
file. Write ordinary directives plainly ("Use X when …", not "CRITICAL: You
MUST use X").

**Why.** When many lines are emphasized, none stands out. Current Claude
models (from Opus 4.5 on) follow plain instructions closely, so emphatic
wording written for older models now causes overtriggering — applying a rule
or tool where it doesn't belong.

Source: https://code.claude.com/docs/en/best-practices#what-you-can-stop-doing
> Older models sometimes needed the emphasis. Current ones follow a plainly worded line, and piling on emphasis mostly makes Claude over-apply the rule.

**How.**

```markdown
Bad:  CRITICAL: You MUST ALWAYS use the search tool!!!
Good: Use the search tool when the answer depends on code you haven't opened.
```

**When NOT to apply.** The one or two rules whose violation is
catastrophic may keep their emphasis — and should also be backed by a
hook or deny rule ([CC-013](../mechanism/CC-013--never-is-deny-or-hook.md)).
