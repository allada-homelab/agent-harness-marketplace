---
type: Best-Practice Rule
title: Script hygiene
description: "Scripts: say run or read, handle errors, explain constants, state dependencies, use the skill-directory variable (or skill-relative paths for portable skills)."
tags: [error-handling, dependencies]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:40.398814Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:34.656551Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:40.398814Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** `SKILL.md` says whether to *run* or *read* each script. Scripts
handle their own errors with specific messages, explain every constant,
state their dependencies, and are referenced through
`${CLAUDE_SKILL_DIR}` (or `${CLAUDE_PROJECT_DIR}` for project files).

**Why.** A raw traceback costs Claude turns to decode; a magic number
can't be adjusted safely; an undeclared dependency fails at import; a
relative path breaks when the working directory isn't the skill
directory. `${CLAUDE_SKILL_DIR}` resolves to the skill's own directory
(in a plugin, the skill's subdirectory, not the plugin root).

Source: https://code.claude.com/docs/en/skills#available-string-substitutions
> The directory containing the skill's `SKILL.md` file. For plugin skills, this is the skill's subdirectory within the plugin, not the plugin root.

**How.**

```markdown
Run `python ${CLAUDE_SKILL_DIR}/scripts/validate.py fields.json` (needs `pip install pypdf`).
```

**When NOT to apply.** Skills with no scripts. A skill that must also
load on a harness without Claude Code's `${CLAUDE_*}` variables uses
skill-relative paths (`./scripts/x.py`) instead; every other part of this
rule still applies.
