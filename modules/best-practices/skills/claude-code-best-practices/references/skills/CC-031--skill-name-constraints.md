---
type: Best-Practice Rule
title: "`name` constraints"
description: "`name`: at most 64 lowercase-hyphen characters, unique, no reserved words (`computer-use`), not vague; no `synced` or `anthropic-skills` folder."
tags: [schema, compatibility]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:39:17.327485Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
  - {by: "agent:claude-code", at: "2026-12-21T11:41:31.045569Z", x-bp-against: "claude-code 2.1.353 (fbe9d926ef10)"}
---

**What.** `name` is at most 64 characters of lowercase letters, digits
and hyphens, with no XML tags, and contains neither "anthropic" nor
"claude". Prefer a gerund (`processing-pdfs`) or noun phrase
(`pdf-processing`), never vague (`helper`, `utils`). Don't name a skill
folder `synced` or `anthropic-skills`. The folder (or command file) name follows the same
character rules: no hidden, direction-changing or blank-like characters,
`<` or `>`. Each `name` is unique among the skills a plugin or
`.claude/skills` ships, and is not `computer-use`.

**Why.** The character rules and reserved words are platform validation
for uploaded skills. The folder names are reserved by Claude Code:
`~/.claude/skills/synced/` holds skills downloaded from claude.ai (a
later sync can overwrite it, and an authored skill named `synced` in any
capitalization is skipped), and an `anthropic-skills` folder outside a
plugin doesn't load. A vague name gives Claude nothing to discriminate
on.

Claude Code skips a skill whose file or folder name has hidden,
direction-changing or blank-like characters or `<` / `>` (its `name:` is
ignored). When two skill folders share a name only one is reachable
(`/plugin` warns). `computer-use` is reserved on Macs with computer use
on, and a skill or command so named stops loading.

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Changed skill and command loading: one whose file or folder name has hidden, direction-changing or blank-like characters, `<` or `>` is no longer offered until renamed; such a `name:` is ignored

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Fixed a plugin skill name running a different skill from one session to the next when two skill folders get the same name, and added a `/plugin` warning that names the folders

Source: https://github.com/anthropics/claude-code/blob/fbe9d926ef1009f0e584ff97c4c9126771349f2c/CHANGELOG.md
> Changed `computer-use` to a reserved skill name on Macs with computer use on: your own skill or command of that name stops loading, and a start-up notice says to rename it

**How.**

```yaml
name: reviewing-migrations
```

Checking this is a review or grep step: list skill folder names and look
for duplicates, non-ASCII or `<` / `>` characters. Observed on Claude Code
2.1.353: `claude plugin validate` flagged neither a duplicate name nor a
hidden character (it reported "Hosts not read for: skills"), so don't
rely on it for this.

**When NOT to apply.** A skill that only ever loads from disk in Claude
Code tolerates the reserved words (this library's own
`claude-code-best-practices` does), but can't be uploaded unchanged.
