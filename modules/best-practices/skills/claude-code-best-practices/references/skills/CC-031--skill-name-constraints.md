---
type: Best-Practice Rule
title: "`name` constraints"
description: "`name`: at most 64 lowercase-hyphen characters, no reserved words, not vague; no `synced` or `anthropic-skills` folder."
tags: [schema, compatibility]
x-bp-when: skills
---

**What.** `name` is at most 64 characters of lowercase letters, digits
and hyphens, with no XML tags, and contains neither "anthropic" nor
"claude". Prefer a gerund (`processing-pdfs`) or noun phrase
(`pdf-processing`), never vague (`helper`, `utils`). Don't name a skill
folder `synced` or `anthropic-skills`.

**Why.** The character rules and reserved words are platform validation
for uploaded skills. The folder names are reserved by Claude Code:
`~/.claude/skills/synced/` holds skills downloaded from claude.ai (a
later sync can overwrite it, and an authored skill named `synced` in any
capitalization is skipped), and an `anthropic-skills` folder outside a
plugin doesn't load. A vague name gives Claude nothing to discriminate
on.

**How.**

```yaml
name: reviewing-migrations
```

**When NOT to apply.** A skill that only ever loads from disk in Claude
Code tolerates the reserved words (this library's own
`claude-code-best-practices` does), but can't be uploaded unchanged.
