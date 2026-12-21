---
type: Best-Practice Rule
title: List `.claude` in `worktree.sparsePaths`
description: When project settings set `worktree.sparsePaths`, include `.claude` in the list, or sparse worktrees lose the project's settings, hooks and rules.
tags: [configuration, monorepo, filesystem]
x-bp-when: sparse-worktree
generated: {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:40:25.212971Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** When project settings set `worktree.sparsePaths` (the directories
`claude --worktree` checks out through git sparse-checkout in a large monorepo),
include `.claude` in the list beside the code directories.

**Why.** A sparse checkout holds only the listed directories plus root files.
Without `.claude`, the worktree has no project `.claude/settings.json`,
hooks or `.claude/rules/`, so the agent runs without the repo's guards.
Root files such as `CLAUDE.md` still come along. Upstream fixed its own tip
that suggested a list without it:

Source: 
> Fixed the tip after a slow worktree creation suggesting a `sparsePaths` list without `.claude`, which left worktrees without your project settings and rules

**How.**

```json
{
  "worktree": {
    "sparsePaths": ["services/api", "libs/common", ".claude"]
  }
}
```

Observed on Claude Code 2.1.353 in a throwaway git repo: with
`sparsePaths: ["src"]` the worktree held `. .. .git rootfile src` and no
`.claude`; with `["src", ".claude"]` it held `.claude` containing `rules
settings.json`.

**When NOT to apply.** Repos that do not set `worktree.sparsePaths` (the
default checks out everything).
