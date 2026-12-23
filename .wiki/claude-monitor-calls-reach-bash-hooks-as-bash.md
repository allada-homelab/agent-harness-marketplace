---
type: gotcha
title: Monitor tool calls reach a Bash-matched PreToolUse hook as Bash
description: PreToolUse matcher "Bash" also fires on Monitor calls as tool_name Bash with no timeout_ms; match "Bash|Monitor" to get one call with the real name.
tags: [hooks, modules, transcripts]
generated: {by: okf-wiki/unknown, at: 2026-12-23T20:14:33Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-23T20:14:33Z, commit: 0c84c0c7ade5}
  - {by: okf-wiki/unknown, at: 2026-12-23T20:14:49Z, commit: 0c84c0c7ade5}
sources:
  - {id: monitor-matcher-matrix-2026-12-23, resource: "local hook logging test under claude -p --plugin-dir, Claude Code 2.1.357, 2026-12-23: matcher Bash, Monitor, Bash|Monitor and * compared on one Monitor call"}
  - {id: sleep-guard-blocks-2026-12-23, resource: "local count of sleep-guard PreToolUse blocks in Claude Code transcripts on one machine since 2026-12-09, 2026-12-23: 39 of 73 were Monitor calls"}
---

# Monitor tool calls reach a Bash-matched PreToolUse hook as Bash

## Symptom

A sleep-guard block appears in the transcript as `PreToolUse:Monitor hook error`, yet the hook's matcher says `Bash`. Of 73 sleep-guard blocks since 2026-12-09 on one machine, 39 were Monitor calls [^sleep-guard-blocks-2026-12-23]. Observed on Claude Code 2.1.357.

## What fails

With matcher `"Bash"`, a Monitor call fires the hook with `tool_name` `Bash` and only the `command` and `description` keys in `tool_input`; there is no `timeout_ms`. The hook cannot tell it from a Bash call, so a guard written for Bash also blocks Monitor loops [^monitor-matcher-matrix-2026-12-23]. Separate `"Bash"` and `"Monitor"` entries both fired for the one call, in the main session and in a subagent, so two entries double-fire [^monitor-matcher-matrix-2026-12-23].

## What works

Matcher `"Bash|Monitor"` fires once per call with the real `tool_name` (`Monitor` or `Bash`) and, for Monitor, `timeout_ms`. A single `"*"` entry also fired once, as Monitor [^monitor-matcher-matrix-2026-12-23]. With matcher `"Bash|Monitor"`, a script that passes every `tool_name` except `Bash` let the Monitor loop run, and the same loop as a Bash call was still blocked [^monitor-matcher-matrix-2026-12-23].

## Why

Observed: the transcript did not yet hold the tool call when the hook ran, so looking up `tool_use_id` there does not identify the call [^monitor-matcher-matrix-2026-12-23].

Why Claude Code does this was not looked up.

## Verify

- `modules/sleep-guard/hooks/hooks.json` :: `"matcher": "Bash`
