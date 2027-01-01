---
type: Best-Practice Rule
title: Every line earns its place
description: "Every line earns its place: cut what Claude can infer from the code, standard conventions, and self-evident advice."
tags: [context-budget, documentation]
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:37.967660Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:37.967660Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** For each line in any instruction file, ask whether removing it would
make Claude make a mistake. Cut lines that state what Claude can infer by
reading the code, standard language conventions, or self-evident advice ("write
clean code", "follow best practices"). For the specific `CLAUDE.md`
include/exclude checklist, see [CC-020](../claude-md/CC-020--include-only-non-guessable.md).

**Why.** Instruction files share the context window with the task, and
always-loaded files are paid for on every turn. Filler also dilutes the lines
that matter: when a file is long, Claude is more likely to miss the one
non-obvious rule in it.

Source: https://code.claude.com/docs/en/best-practices#keep-claude-md-short
> …every line in it takes a little of Claude's attention on *every* task, whether it's relevant or not. That's why the file works best when it only holds what Claude couldn't work out from the code itself:

Source: https://code.claude.com/docs/en/memory#write-effective-instructions
> Longer files consume more context and reduce adherence.

**How.**

```markdown
Bad:  Write clean, well-tested code and follow Python conventions.
Good: Run a single test with `uv run pytest tests/x.py::test_y -q`;
      the full suite needs the docker compose stack up.
```

**When NOT to apply.** A line that looks obvious but exists because Claude
got it wrong before stays — note the failure it prevents ([CC-002](CC-002--constraints-state-reason.md)).
