---
type: Best-Practice Rule
title: Body specifies the return format
description: The body specifies the return format; only the final message returns.
tags: [prompting, context-budget]
x-bp-when: subagents
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:35.726053Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:35.726053Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** The body says what to return, for example a concise summary
with `file:line` references.

**Why.** Only the subagent's final message returns to the parent; an
unspecified format comes back as a narrative the parent must re-parse, or
as a file dump that floods the context the subagent was meant to protect.

Source: https://code.claude.com/docs/en/sub-agents
> the verbose output stays in the subagent's context while only the relevant summary returns to your main conversation.

**How.**

```markdown
Return at most 10 findings, each as `file:line — problem — fix`. No preamble.
```

**When NOT to apply.** Never — omitting the return contract defeats the
context-isolation benefit of delegating to a subagent.
