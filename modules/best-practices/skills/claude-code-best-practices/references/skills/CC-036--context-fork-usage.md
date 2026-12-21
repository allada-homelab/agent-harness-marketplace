---
type: Best-Practice Rule
title: "`context: fork` only for self-contained tasks"
description: "`context: fork` only for self-contained task bodies; mind `background` and its narrower tools."
tags: [context-budget, configuration]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:53.812136Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:33.907370Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.724404Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:53.812136Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Use `context: fork` only on a skill whose body is an explicit,
self-contained task. `agent` picks the subagent type; set
`background: false` when the steps need tools a background fork lacks or
the result is needed in the same turn.

**Why.** The forked subagent doesn't see the conversation, so a body that
assumes context ("fix the bug we discussed") fails. `background` defaults
to `true`, background forks get a narrower tool set, and edits a
background fork makes fall outside checkpoints, so `/rewind` doesn't undo
them.

Source: https://code.claude.com/docs/en/skills#run-skills-in-a-subagent
> The subagent doesn't see your conversation history, so the skill's instructions have to stand on their own. … If your skill's steps depend on a tool outside that set, set `background: false` to keep the full tool set. … After one, `/rewind` restores only the files Claude had already edited in your conversation.

**How.**

```yaml
context: fork
agent: Explore
background: false
```

**When NOT to apply.** Reference skills and skills that depend on the
conversation run inline.
