---
type: Best-Practice Rule
title: Narrow permissions and know tool boundaries
description: Allow specific commands, deny sensitive paths with `Read`/`Edit` rules (which also reach Bash readers and Grep, but not interpreters), block reads and writes outside the working directory, and pair with Bash sandboxing.
tags: [permissions, least-privilege]
x-bp-when: hooks
generated: {by: "agent:claude-code", at: "2026-12-21T15:37:04.155688Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:40:24.950462Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "agent:claude-code", at: "2026-12-21T15:37:04.155688Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Allow specific command patterns rather than broad tools (`Bash`),
deny sensitive paths with `Read` / `Edit` rules (a path-scoped `Grep(...)`,
`Glob(...)` or `Write(...)` rule matches nothing), pair
with OS-level Bash sandboxing ([CC-085](CC-085--bash-sandboxing.md)) for autonomy, and use
managed settings for org-wide guardrails. Keep `.env*`
untracked in git per
[REPO-024](../../../repo-best-practices/references/hooks-and-bots/REPO-024--env-files-gitignore.md).

**Why.** A broad allow (`Bash`) pre-approves destructive commands. A
`Read` / `Edit` deny rule is not limited to Claude's own tools: it also refuses
Bash commands whose argument or redirect target names a denied path
(`cat .env`, `< .env`, `tac`, `egrep`), and hides denied files from Grep and
Glob results:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Fixed Bash `Read()`/`Edit()` deny rules not applying to `< file` redirects and reader commands like `tac` and `egrep`; a deny rule on any argument or redirect target now refuses the command

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Fixed Windows permission rules never matching when spelled with backslashes (`~\`, `\\server\share`) or case-variant paths, and Read deny rules not hiding files from Glob/Grep results

Claude Code checks file paths only against `Read` and `Edit` rules, so a
`Grep(path)` entry is accepted but never matches:

Source: https://code.claude.com/docs/en/permissions#path-rules-that-never-match

> A `Grep(docs/**)` deny rule doesn't stop Grep from searching `docs`. Write the `Edit` or `Read` rule in its place

The check still cannot see paths inside an interpreter (`python -c ...`),
and upstream reverted checking lines the permission checker cannot analyze:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Reverted a 2.1.268 change that checked Read and Edit deny rules on Bash lines the permission checker can't analyze (`eval`, `env -C`); commands like `time -p make build` prompt again instead of being denied

So deny rules alone are not a secret boundary; OS-level Bash sandboxing
([CC-085](CC-085--bash-sandboxing.md)) is what enforces filesystem boundaries
against arbitrary shell commands.

**How.**

```json
{
  "permissions": {
    "allow": ["Bash(npm test)", "Bash(git diff *)"],
    "deny": [
      "Read(./.env)",
      "Read(./.env.*)",
      "Read(./secrets/**)"
    ]
  }
}
```

Pair with [CC-085](CC-085--bash-sandboxing.md) (`sandbox.enabled: true`) whenever `Bash` is
permitted without per-command review.

When committed settings run bypass or auto mode, or unattended agents, also
refuse paths outside the working directories:

```json
{
  "permissions": {
    "blockReadsOutsideWorkingDirectories": true,
    "blockWritesOutsideWorkingDirectories": true
  }
}
```

`blockWritesOutsideWorkingDirectories` needs Claude Code 2.1.314 or newer and
`blockReadsOutsideWorkingDirectories` 2.1.257 or newer:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Added `permissions.blockWritesOutsideWorkingDirectories`: Write, Edit and NotebookEdit refuse paths outside the working directories in every permission mode

Not run live: whether a deny rule refuses `cat .env` (needs a model call).

**When NOT to apply.** Never leave broad tool allows or unguarded secret
files in committed project settings — every contributor and CI run inherits
them.
