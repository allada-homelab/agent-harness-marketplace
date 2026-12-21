---
type: runbook
title: Sweep only some sources of a domain with a filtered rules-sweep run
description: "prepare.py --delta skips sources upstream.json never pinned: run it in full, filter args.json, shards and topics to those sources, then launch; omitted rules are judged silent, not wrong."
tags: [best-practices-maintainer, rules-sweep]
generated: {by: okf-wiki/unknown, at: 2026-12-21T15:00:15Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-21T15:00:15Z, commit: 8d626c3b3b69}
sources:
  - {id: s1, resource: modules/best-practices-maintainer/skills/rules-sweep/scripts/prepare.py, title: "--delta skip message for sources with no checked release or commit"}
  - {id: s2, resource: modules/best-practices-maintainer/workflows/rules-sweep.workflow.js, title: "judge prompt: Silent is not wrong"}
---

# Sweep only some sources of a domain with a filtered rules-sweep run

## When

Use this when the sweep must cover only some of a domain's sources, such as the ones `upstream.json` never pinned. `--delta` cannot reach those.[^s1]

## Steps

1. Run `prepare.py` in full mode, not `--delta`. In `--delta` it prints `prepare.py: --delta: skipping <name>: <rules-dir>/upstream.json has no checked release or commit for <repo>` for every unpinned source and never packs it.[^s1]
2. Filter `args.json`'s `sources`, the shards' files and the topics to the chosen sources. Drop topics those sources do not touch.
3. Launch the workflow on the filtered set.
4. Afterwards pin each swept source in `upstream.json` (see [[upstream-json-tag-pin-form]]) so later runs can use `--delta`.

Observed in one containers run (wf_0e241f3a-387): the full prepare gave 25 shards and 181 files over 12 sources. Filtering to the 9 unpinned sources gave 4 shards and 15 files. Dropping the 4 unrelated topics avoided 4 Opus judges reading whole topics. The run used 15 agents, 1.37M subagent tokens and about 20 minutes, and returned 18 keep, 20 update, 2 new and 11 reject.

## Check it worked

Rules the subset does not mention are reported as silent, not wrong: the judge prompt says "Silent is not wrong: the rule may rest on another source", so rules from omitted sources are not penalised.[^s2] Judge the results with that in mind.

## Verify

- `modules/best-practices-maintainer/workflows/rules-sweep.workflow.js` :: `Silent is not wrong: the rule may rest on another source`
