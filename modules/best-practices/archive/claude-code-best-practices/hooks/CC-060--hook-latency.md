---
type: Best-Practice Rule
title: Hooks are fast
description: Synchronous hooks are fast; `/doctor` flags slow ones.
tags: [performance]
x-bp-when: hooks
generated: {by: "agent:claude-code", at: "2026-12-21T15:35:43.410582Z"}
verified:
  - {by: "agent:claude-code", at: "2026-12-21T15:35:30.751661Z", x-bp-against: "code.claude.com docs 2026-12-21"}
  - {by: "agent:claude-code", at: "2026-12-21T15:35:43.410582Z", x-bp-against: "code.claude.com docs 2026-12-21"}
---

**What.** Synchronous hooks finish quickly; `/doctor` flags slow ones.
Offload non-blocking work to `"async": true` ([CC-084](CC-084--hook-if-filter-async.md)).

**Why.** Synchronous hooks run inline on every matching event; a slow
`PostToolUse` hook adds its latency to every edit for the rest of the
session.

Source: https://code.claude.com/docs/en/hooks#run-hooks-in-the-background
> On most events, hooks block Claude's execution until they complete. For long-running tasks like deployments, test suites, or external API calls, set `"async": true` to run the hook in the background while Claude continues working.

**How.** Scope `matcher` and `"if":` ([CC-084](CC-084--hook-if-filter-async.md)) tightly and pass
only the changed file to the formatter or linter, not the entire repository.

**When NOT to apply.** A `Stop` gate that runs a bounded test suite is
deliberately slower — keep it on `Stop`, never on `PostToolUse`.
