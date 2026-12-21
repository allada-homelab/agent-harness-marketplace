---
type: Best-Practice Rule
title: Include what Claude can't guess; exclude what it can
description: Include what Claude can't guess (commands, quirks, gotchas); exclude file-by-file summaries and what it can learn from code.
tags: [context-budget, documentation]
x-bp-when: claude-md
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:38.681963Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:38.681963Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Applying [CC-001](../instructions/CC-001--every-line-earns-place.md) specifically to
`CLAUDE.md`: include build/test commands Claude can't guess, how to run a
single test, style rules that differ from defaults, repository etiquette
(branches, PR conventions), architectural decisions, environment quirks
(required env vars), and non-obvious gotchas. Exclude file-by-file codebase
summaries, standard language conventions, tutorials, and frequently changing
status notes.

**Why.** The included categories are what Claude gets wrong without being
told; the excluded categories go stale quickly while charging always-loaded
context tokens on every turn.

Source: https://code.claude.com/docs/en/best-practices#keep-claude-md-short
> the file works best when it only holds what Claude couldn't work out from the code itself:

Source: https://code.claude.com/docs/en/memory#my-claude-md-is-too-large
> it cuts content Claude can derive from the codebase, such as directory layouts, dependency lists, and architecture overviews, and keeps pitfalls, rationale, and conventions that differ from tool defaults.

**How.**

```markdown
## Commands
- Single test: `uv run pytest tests/test_api.py::test_login -q`
- API tests need `DATABASE_URL`; `make db` starts one.
```

**When NOT to apply.** Never include self-evident filler or file-by-file code
tours in `CLAUDE.md` — Claude can read the repository directly, and stale
descriptions actively mislead it.
