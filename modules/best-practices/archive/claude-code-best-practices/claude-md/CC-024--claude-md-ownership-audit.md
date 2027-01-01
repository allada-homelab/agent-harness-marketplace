---
type: Best-Practice Rule
title: Own and audit checked-in CLAUDE.md
description: A checked-in `CLAUDE.md` has a `CODEOWNERS` owner and is audited with `/doctor` and `/doctor prompt-audit`.
tags: [code-review, linting]
x-bp-when: claude-md
x-bp-requires: claude-code>=2.1.283
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:48.494303Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:39.169310Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:48.494303Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** A checked-in `CLAUDE.md` has an owner in `CODEOWNERS`
([REPO-008](../../../repo-best-practices/references/hooks-and-bots/REPO-008--codeowners-review-routing.md))
and is reviewed like code. Run `/doctor` to get proposed cuts for content
Claude can derive from the codebase, and `/doctor prompt-audit` to find
outdated or conflicting instructions.

**Why.** `CLAUDE.md` drifts: commands get renamed, conventions change, and
nobody notices the instruction file still says the old thing — which
Claude then follows faithfully.

Source: https://code.claude.com/docs/en/memory#audit-your-instruction-files
> Claude looks for problems such as instructions written for older models, references to files or commands that don't exist, and files that contradict each other.

Source: https://code.claude.com/docs/en/memory#audit-your-instruction-files
> `/doctor prompt-audit` requires Claude Code v2.1.283 or later.

**How.** Add `CLAUDE.md` and `.claude/` to `CODEOWNERS`
([REPO-008](../../../repo-best-practices/references/hooks-and-bots/REPO-008--codeowners-review-routing.md));
run `/doctor prompt-audit` when reviewing changes to instruction files.

**When NOT to apply.** A personal, uncommitted `CLAUDE.local.md` needs no
owner beyond its author. On Claude Code versions older than 2.1.283,
`/doctor prompt-audit` is unavailable — still review `CLAUDE.md` via
`CODEOWNERS` and `/doctor`.
