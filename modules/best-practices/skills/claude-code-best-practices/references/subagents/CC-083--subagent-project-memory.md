---
type: Best-Practice Rule
title: "Give a recurring subagent `memory: project`, and remember it adds write tools"
description: "A recurring subagent gets `memory: project` for notes that persist across runs; it adds `Read`/`Write`/`Edit` and does nothing while auto memory is off."
tags: [memory, permissions]
x-bp-when: subagents
x-bp-requires: claude-code>=2.1.33
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:52.610217Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:36.235253Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:52.610217Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** For a subagent that does the same job repeatedly (a reviewer, a
triager), set `memory: project` in its frontmatter so it keeps its own
notes between conversations in `.claude/agent-memory/<name>/`. Use `user`
for notes that should follow you across projects and `local` for
project-specific notes that stay out of git.

**Why.** A subagent starts every run without the conversation or the main
session's auto memory, so a correction you gave a reviewer last week is
gone. The field fixes that, but it also enables `Read`, `Write` and `Edit`
on the subagent so it can manage its memory files, which undoes a read-only
`tools:` list ([CC-052](CC-052--subagent-minimum-tools.md)). And it only works while auto memory is
on: with `autoMemoryEnabled: false` or `CLAUDE_CODE_DISABLE_AUTO_MEMORY`
set, the field has no effect and the subagent runs without memory.

Source: https://code.claude.com/docs/en/sub-agents#enable-persistent-memory
> Claude Code adds Read, Write, and Edit to the subagent's tools, and they work outside the memory directory too.

Source: https://code.claude.com/docs/en/sub-agents#enable-persistent-memory
> if you turn auto memory off, with the `autoMemoryEnabled` setting or `CLAUDE_CODE_DISABLE_AUTO_MEMORY`, the `memory` field has no effect and the subagent launches without the memory instructions or the memory tool access described below.

**How.**

```markdown
---
name: code-reviewer
description: Reviews diffs for correctness bugs. Use after non-trivial edits.
tools: Read, Grep, Glob
memory: project
---

Before you review, read your memory for patterns you have seen in this
repo. After you review, save what you learned and why it matters.
```

Review the notes in version control like any other checked-in
instruction file ([CC-024](../claude-md/CC-024--claude-md-ownership-audit.md)).

**When NOT to apply.** One-off subagents; subagents that must never write
(drop `memory`, or use a hook to confine its writes); teams where each
developer's notes would diverge (`project` is shared via git, `local` is
not). Below v2.1.33 the field is ignored.
