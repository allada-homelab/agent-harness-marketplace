---
type: Best-Practice Rule
title: Write permission rules as complete `Tool(pattern)` with a spaced wildcard
description: Name the tool in every permission rule (`Bash(rm -rf *)`, never bare `rm -rf`), put a space before a Bash wildcard, and keep `*` out of env-var values.
tags: [permissions, configuration, error-handling]
x-bp-when: hooks
generated: {by: "process:rules-sweep", at: "2026-12-21T11:40:24.670161Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:40:24.670161Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** Every entry in `permissions.allow`, `deny` and `ask` (and in
`--allowedTools` / `--disallowedTools`) is a complete rule that names its
tool: `Bash(rm -rf *)`, never bare `rm -rf`. A Bash prefix rule puts a space
before the wildcard (`Bash(ls *)`, not `Bash(ls*)`). No `*` sits inside an
env-var value (`Bash(PORT=* npm run dev)`); give the variable an exact value.

**Why.** A rule that does not parse is skipped, so a deny written without a
tool name protects nothing and nothing tells the author. Upstream refuses
such rules in `/permissions` and warns at startup:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Improved `/permissions` to refuse a rule that would be skipped at the next start, such as `rm -rf` with no tool name, and to show the reason

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Added a start-up warning for Bash allow rules with a `*` in a variable's value, such as `Bash(PORT=* npm run dev)`

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Added a startup warning when an `--allowedTools`, `--disallowedTools` or `--tools` value has an entry that doesn't look like a complete rule

An attached wildcard (`Bash(ls*)`) also matches commands that merely start
with those letters, and upstream fixed it skipping the prompt in some cases:

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Fixed Bash allow rules with an attached wildcard, such as `Bash(ls*)`, skipping the permission prompt in some cases; a rule that names a variable, such as `Bash(NODE_ENV*)`, now asks

**How.**

```json
{
  "permissions": {
    "deny": ["Bash(rm -rf *)"],
    "allow": ["Bash(ls *)", "Bash(PORT=3000 npm run dev)"]
  }
}
```

Observed on Claude Code 2.1.353, with `--settings` holding deny `rm -rf` and
allow `Bash(PORT=* npm run dev)`: "Invalid permission rule "rm -rf" was
skipped: Tool names must start with uppercase. Use a rule like Bash(ls *) or
Edit(src/**)", and "Bash(PORT=* npm run dev) has a * in a variable's value.
A * also matches spaces...". `Bash(ls*)` drew no warning on 2.1.353, so that
part rests on the changelog entry above.

**When NOT to apply.** A `deny` or `ask` rule that should also catch
commands sharing a prefix may keep the attached wildcard on purpose; the
warning and the skipped prompt concern `allow` rules.
