---
type: gotcha
title: /goal skips its check while background work runs
description: /goal skips its check on any turn that ends with background work running, so a fan-out run goes unevaluated; keep the deadline in a state file, not in the goal text.
tags: [watch, workflows]
generated: {by: okf-wiki/unknown, at: 2026-12-23T18:33:44Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-23T18:33:44Z, commit: 9c708e0d6560}
sources:
  - {id: goal-docs, resource: https://code.claude.com/docs/en/goal.md}
  - {id: goal-session-logs, resource: "Claude Code 2.1.357, session logs of three /goal fan-out runs (attachment.type goal_status entries)"}
---

# /goal skips its check while background work runs

## Symptom

A `/goal` set to drive a fan-out of background agents is not evaluated while they run. On Claude Code 2.1.357, two of three observed fan-out runs had zero goal evaluations, and the third had none while its agents worked [^goal-session-logs].

## What fails

Claude Code skips the goal check on any turn that ends while a subagent or background shell command is still running [^goal-docs]. The evaluator "doesn't run commands or read files independently", so it knows the time only from what the conversation printed [^goal-docs].

A goal whose condition names a clock time keeps that deadline. In one observed run, the user ended the run early, and the goal came back "not met" 12 times, 11 of them in about 90 seconds. It cleared only after the named time had passed [^goal-session-logs].

## What works

Keep the deadline in a state file that a command can extend or end. Run one background command that exits when the phase changes; its exit wakes the session. `mega-run` does this. Observed: the orchestrators were woken by their background alarms and finishing agents, not by the goal [^goal-session-logs].

To change the plan when a goal is already set, the user types `/goal clear` or sets a new `/goal`.

## Why

The skip rule and the evaluator's lack of file access are documented [^goal-docs]. The stuck deadline and the wake-up source are observed in the session logs [^goal-session-logs].

Inferred: no documented way exists for a skill, plugin or hook to set a goal. Confirm by searching the hooks and skills docs for a goal-setting field or command.

## Verify

- `modules/mega-run/skills/mega-run/mega_run.py` :: `def cmd_wait`
