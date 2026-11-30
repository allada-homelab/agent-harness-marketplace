---
type: Best-Practice Rule
title: Narrow `allowed-tools`
description: Keep `allowed-tools` narrow (comma-separated or YAML list); a broad grant in a committed skill is a security finding.
tags: [least-privilege, permissions]
x-bp-when: skills
---

**What.** Grant the narrowest pattern that works (`Bash(git diff *)`, not
`Bash`), formatted as a comma-separated string or a YAML list in skill
frontmatter.

**Why.** `allowed-tools` pre-approves those tools whenever the skill is
active. Claude Code documents that workspace trust doesn't gate this
field for a project skill in a `-p` run, so a broad grant in a
committed repository skill is a security finding: anyone running Claude
non-interactively in that checkout inherits it.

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
