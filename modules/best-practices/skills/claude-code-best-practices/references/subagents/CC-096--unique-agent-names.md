---
type: Best-Practice Rule
title: Give each agent a unique name that no built-in agent uses
description: Give every agent file a `name` no other agent file and no built-in agent (`Explore`, `Plan`, `general-purpose`) uses.
tags: [configuration, compatibility]
x-bp-when: subagents
generated: {by: "process:rules-sweep", at: "2026-12-21T11:39:17.458667Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:17.458667Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** Every `.claude/agents/*.md` and plugin `agents/*.md` declares a
`name` that no other agent file in the repo declares and that no built-in
agent (`Explore`, `Plan`, `general-purpose`) uses.

**Why.** When two user or project agent files share a name Claude Code
loads only one, and before 2.1.330 the file-search order decided which.
Since 2.1.349, self-hosted runner sessions without workspace trust ignore
a repo agent named like a built-in, including its `tools` and `maxTurns`
limits, and run the built-in.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Fixed the choice between two user or project agent files declaring the same name depending on the order the file search listed them

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Self-hosted runner: Changed (breaking) sessions without workspace trust to ignore a repository's agent named like a built-in one, such as `Explore`, along with its tool and turn limits; rename it

Observed on Claude Code 2.1.353 (init event, no model call): two files
declaring the same name listed as one agent, and a repo agent named
`Explore` listed once. Which file won, and the self-hosted-runner path,
were not observable.

**How.** Check for duplicates and rename any built-in collision, for
example to `repo-explorer`:

```sh
grep -h '^name:' .claude/agents/*.md agents/*.md | sort | uniq -d
```

The command prints nothing, and no name matches a built-in.

**When NOT to apply.** Never.
