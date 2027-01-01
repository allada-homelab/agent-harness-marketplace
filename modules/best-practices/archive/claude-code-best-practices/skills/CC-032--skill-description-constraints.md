---
type: Best-Practice Rule
title: "`description` constraints"
description: "`description`: third person, what and when in the user's words, key use case first, no overlap with other skills."
tags: [documentation, prompting]
x-bp-when: skills
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:39.105286Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:33.266766Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.105286Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** `description` is non-empty, at most 1,024 characters, has no
XML tags, is written in third person, states what the skill does and
when to use it in the words a user would actually say, puts the key use
case first, and doesn't overlap another skill's description so much that
Claude can't choose between them.

**Why.** The description is what Claude matches tasks against. Claude
Code truncates `description` plus `when_to_use` at 1,536 characters in
the skill listing, and the listing as a whole has a budget of about 1% of
the context window, so descriptions can be cut or dropped — whatever
comes first is what survives.

Source: https://code.claude.com/docs/en/skills#frontmatter-reference
> Put the key use case first: the combined `description` and `when_to_use` text is truncated at 1,536 characters in the skill listing to reduce context usage.

Source: https://code.claude.com/docs/en/skills#skill-descriptions-are-cut-short
> The budget scales at 1% of the model's context window.

**How.**

```yaml
description: Reviews database migrations for locking and rollback risk. Use when a migration file is added or changed, or the user asks whether a migration is safe to deploy.
```

**When NOT to apply.** Never — every skill requires a clear, non-overlapping
description so the harness can match or display it reliably.
