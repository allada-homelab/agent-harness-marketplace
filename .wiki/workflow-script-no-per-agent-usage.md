---
type: gotcha
title: Workflow scripts cannot read per-agent token usage
description: "A Claude Code Workflow script cannot read per-agent token usage: budget.spent() is turn-wide, so rules-sweep's output_tokens is a delta, not a run's cost."
tags: [rules-sweep, workflows, cost]
generated: {by: okf-wiki/unknown, at: 2026-12-21T10:05:41Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-21T10:05:41Z, commit: d5ab656f8d14}
sources:
  - {id: s1, resource: "Claude Code Workflow tool reference, version as of 2026-12-21", title: "Workflow API: budget.spent() and agent() return values"}
  - {id: s2, resource: modules/best-practices-maintainer/workflows/rules-sweep.workflow.js, title: rules-sweep workflow output_tokens}
  - {id: s3, resource: modules/agent-transcripts/skills/transcript-query/SKILL.md, title: "transcript-query: subagents/workflows layout"}
---

# Workflow scripts cannot read per-agent token usage

## Symptom

`rules-sweep` returns `output_tokens`, but it is a single turn-wide number, not a
per-agent cost [^s2]. Seen on the Claude Code Workflow tool as of 2026-12-21.

## What fails

observed: the Workflow reference says `budget.spent()` returns output tokens spent
this turn across the main loop and all workflows, and that the pool is shared, not
per-workflow. `agent()` returns only the subagent's text or schema object [^s1].

observed: the workflow records `spent0 = budget.spent()` at start and returns
`output_tokens: budget.spent() - spent0` [^s2].

Inferred: the delta also counts main-loop output produced during the run. Confirm by
running a workflow while the main loop produces output and comparing its
`output_tokens` with the transcript totals.

Inferred: no other usage API exists; none is listed in the reference [^s1]. Confirm by
searching the Workflow tool reference for a per-agent usage field.

## What works

Compute a run's full cost from its agents' transcripts, under
`subagents/workflows/<run>/agent-*.jsonl`, with the transcript-query recipe [^s3].

## Why

observed: the Workflow API exposes only the turn-wide `spent()` counter and each
agent's return value [^s1], so the script cannot attribute tokens to one agent [^s2].

## Verify

- `modules/best-practices-maintainer/workflows/rules-sweep.workflow.js` :: `output_tokens`
