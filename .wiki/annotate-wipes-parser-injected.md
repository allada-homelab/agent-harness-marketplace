---
type: gotcha
title: annotate() resets parser-set injected flags on non-system rows
description: annotate() in transcripts.py clears injected on every non-system row outside its target set; keep harness-injected turns as role=system or the flag is wiped.
tags: [sqlite, injection]
generated: {by: okf-wiki/claude, at: 2026-12-26T14:10:36Z}
verified:
  - {by: okf-wiki/claude-haiku-5-5, at: 2026-11-01T14:44:38Z, commit: bae30dea28b6}
  - {by: okf-wiki/claude, at: 2026-12-26T14:10:36Z, commit: 5720bcb07a17}
sources:
  - {id: test-guard, resource: "modules/agent-transcripts/test/test_ingest.py :: test_injected_claude_turns_stay_injected_after_annotate"}
  - {id: session-2026-11-01, resource: "local work 2026-11-01 on fix-transcripts-native-author-and-coverage: harness-injected Claude and dsh user turns"}
---

# annotate() resets parser-set injected flags on non-system rows

## Symptom

Harness-injected user turns (Claude `isMeta`, `isCompactSummary`, `origin.kind`; dsh `source.kind`) are marked `injected = 1` by the parser, then come back as `injected = 0` after `transcripts.py annotate` runs [^session-2026-11-01].

## What fails

`annotate()` works out from scratch which rows are flagged and corrects every row that differs. A flagged row that is neither a cross-session repeat nor `role = 'system'` is cleared [^session-2026-11-01].

## What works

The parser writes harness-injected turns as `role = 'system'`. Every `system` row is among the wanted ones, so they stay flagged. `test_injected_claude_turns_stay_injected_after_annotate` guards this [^test-guard].

## Why

`annotate()` recomputes from `norm_key` and `role` on every run. A parser-set `injected` flag on a `user` row is not among the wanted ones, so the next run clears it.

## Verify

- `modules/agent-transcripts/skills/transcript-ingest/transcripts.py` :: `annotate`
