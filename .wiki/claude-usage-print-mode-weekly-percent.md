---
type: gotcha
title: claude -p /usage prints the weekly usage percent
description: claude -p "/usage" prints the weekly Claude Code usage percent with no model turn; match the (all models) line, and treat a missing match as unknown, never 0%.
tags: [claude-p, cost]
triggers:
  commands: [claude -p "/usage"]
generated: {by: okf-wiki/unknown, at: 2026-12-23T18:33:30Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-23T18:33:30Z, commit: 9c708e0d6560}
sources:
  - {id: statusline-docs, resource: https://code.claude.com/docs/en/statusline.md}
  - {id: run-2-1-357, resource: "Claude Code 2.1.357, local runs of claude -p \"/usage\" --output-format json (num_turns, total_cost_usd, result text, session-file check)"}
---

# claude -p /usage prints the weekly usage percent

## Symptom

A script needs the weekly Claude Code usage percent. `claude -p "/usage" --output-format json` returns it as text in `result`, on Claude Code 2.1.357 [^run-2-1-357].

## What fails

Taking the first percent in the output is wrong. The output has one line per separately limited model. The observed "all models" line reads `Current week (all models): 16% used · day 1 of 7 · resets Dec 30 at 3am (America/New_York)` [^run-2-1-357]. Match only that line. When no match is found, report unknown, never 0%.

## What works

Add `--no-session-persistence --setting-sources "" --strict-mcp-config`. Observed on one sample each, on a loaded host: no session file was left under the Claude projects directory, and the call took about 6 s instead of 9 s [^run-2-1-357].

## Why

Observed: the call ran with `num_turns` 0 and `total_cost_usd` 0, so it uses no model turn and no tokens [^run-2-1-357].

Observed: the statusline docs document `rate_limits.seven_day.used_percentage` (0 to 100) and `resets_at` (epoch seconds) on the status line's stdin, only for subscribers and only after the session's first API response [^statusline-docs]. That fits a display, not a command another process runs.

Inferred: the hooks page's common input fields carry no rate-limit data, and no page documents `claude -p "/usage"` as an interface, so its text may change in any version. Confirm by reading the hooks docs for rate-limit fields and re-running the command on each new Claude Code version.

## Verify

- `modules/mega-run/skills/mega-run/mega_run.py` :: `def read_weekly`
