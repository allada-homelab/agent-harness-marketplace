---
type: Best-Practice Rule
title: Repeated format instructions are an output style
description: Repeated "be shorter" or format instructions become an output style.
tags: [prompting, configuration]
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:32.144716Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:32.144716Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** "Be shorter" or "use this format" instructions repeated across
files or turns become an output style.

**Why.** An output style sets response format at the system-prompt level
for the whole session; the same instruction scattered through `CLAUDE.md`
and skills competes with everything else and is followed inconsistently.

Source: https://code.claude.com/docs/en/output-styles
> An output style is a set of instructions that sets Claude's role, tone, and response format for every response in a session.

**How.** Create an output style with the format rules
([CC-066](../output-styles/CC-066--keep-coding-instructions.md)), and delete the scattered copies.

**When NOT to apply.** A format rule specific to one task belongs in that
task's skill.
