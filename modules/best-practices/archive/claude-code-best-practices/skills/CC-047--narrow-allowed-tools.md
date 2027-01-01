---
type: Best-Practice Rule
title: Narrow `allowed-tools`
description: Keep `allowed-tools` narrow (comma-separated or YAML list); a broad grant in a committed skill is a security finding.
tags: [least-privilege, permissions]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:40.559042Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:34.817382Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:40.559042Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Grant the narrowest pattern that works (`Bash(git diff *)`, not
`Bash`), formatted as a comma-separated string or a YAML list in skill
frontmatter.

**Why.** `allowed-tools` pre-approves those tools whenever the skill is
active. Claude Code documents that workspace trust doesn't gate this
field for a project skill in a `-p` run, so a broad grant in a
committed repository skill is a security finding: anyone running Claude
non-interactively in that checkout inherits it.

Source: https://code.claude.com/docs/en/skills#pre-approve-tools-for-a-skill
> Claude Code applies a project skill's `allowed-tools` even in a `-p` run in a folder you've never trusted. A skill can grant itself broad tool access, so review the `allowed-tools` of skills checked into a repository before you run Claude Code there.

**How.**

```yaml
# Comma-separated string:
allowed-tools: Read, Grep, Bash(git diff *), Bash(git log *)

# Or YAML list:
allowed-tools:
  - Read
  - Grep
  - Bash(git diff *)
  - Bash(git log *)
```

**When NOT to apply.** Never widen `allowed-tools` on a committed repository
skill — every contributor and headless CI run inherits it; a personal,
uncommitted skill's grant is the user's own call.
