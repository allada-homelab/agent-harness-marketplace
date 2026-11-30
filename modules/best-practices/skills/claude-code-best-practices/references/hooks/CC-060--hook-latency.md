---
type: Best-Practice Rule
title: Hooks are fast
description: Synchronous hooks are fast; `/doctor` flags slow ones.
tags: [performance]
x-bp-when: hooks
---

**What.** Synchronous hooks finish quickly; `/doctor` flags slow ones.
Offload non-blocking work to `"async": true` ([CC-084](CC-084--hook-if-filter-async.md)).

**Why.** Synchronous hooks run inline on every matching event; a slow
`PostToolUse` hook adds its latency to every edit for the rest of the
session.

**How.** Scope `matcher` and `"if":` ([CC-084](CC-084--hook-if-filter-async.md)) tightly and pass
only the changed file to the formatter or linter, not the entire repository.

**When NOT to apply.** A `Stop` gate that runs a bounded test suite is
deliberately slower — keep it on `Stop`, never on `PostToolUse`.
