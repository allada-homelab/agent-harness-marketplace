---
type: gotcha
title: A blocked call names a hook number, not the plugin
description: "'PreToolUse:Bash hook error: [command hook 13]' in a transcript does not say which plugin blocked. Since Claude Code 2.1.317 it is a number, so match the message text to the hook's source."
tags: [hooks, modules, transcripts]
generated: {by: okf-wiki/unknown, at: 2026-12-23T19:58:26Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-23T19:58:26Z, commit: edff45e5530e}
sources:
  - {id: count-2026-12-23, resource: "local count over all Claude Code transcripts on one machine, 2026-12-23: PreToolUse hook errors by Claude Code version and by form of the bracket"}
  - {id: hook-only-2026-12-23, resource: "local transcripts of 14 days, 2026-12-23: 73 blocks by the sleep-guard hook, found by message text"}
---

# A blocked call names a hook number, not the plugin

## Symptom

You count how often a module's hook blocked a call, search the transcripts for the module's name or its script, and find almost nothing. A module that is only a hook looks unused.

## What fails

The tool result of a blocked call starts with `PreToolUse:<Tool> hook error: [<x>]: <message>`. Up to Claude Code 2.1.316, `<x>` was the hook's command, with the plugin's path in it. From 2.1.317 on it is nearly always `command hook <N>`: 400 of 404 blocks in versions 2.1.317 to 2.1.357 [^count-2026-12-23]. The number is not a stable name for a plugin.

## What works

Match the message text. Take the fixed strings from the hook's source and look for them in the tool result. A message that begins with the module's name (`sleep-guard: blocked ...`) makes this easy, so give each hook message that prefix. Keep the `<Tool>` part when you count: 39 of 73 sleep-guard blocks were on `Monitor`, not `Bash` [^hook-only-2026-12-23].

Rows of type `attachment` (`hook_success`) do carry the hook's `command`. Blocked tool calls had no such row in the 400 newest files [^count-2026-12-23].

## Why

Observed only; why Claude Code changed the text is not established.

## Verify

- none: behaviour of Claude Code itself, not of a file in this repo
