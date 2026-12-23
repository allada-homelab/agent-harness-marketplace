---
type: gotcha
title: Plugin bin/ is on the agent's PATH but not in hook PATH
description: A hook's shutil.which("<cli>") says a plugin CLI is not on PATH while the agent's Bash finds it. Hook PATH lacks plugin bin/, so tell the agent to type the plain command.
tags: [paths, modules]
generated: {by: okf-wiki/unknown, at: 2026-12-23T15:32:56Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-23T15:32:56Z, commit: 06f1209379c8}
sources:
  - {id: cc-2.1.357, resource: "Claude Code 2.1.357, observed 2026-12-23: switchboard 0.11.0 SessionStart hook text and the Bash tool's command -v result in the same session"}
  - {id: transcripts-15-days, resource: "local transcript count over 15 days of switchboard calls by path form, observed 2026-12-23 (brief evidence)"}
---

# Plugin bin/ is on the agent's PATH but not in hook PATH

## Symptom

The switchboard 0.11.0 SessionStart hook printed "The CLI isn't on PATH here", yet `command -v switchboard` in the same session's Bash tool returned the plugin cache bin path [^cc-2.1.357]. A subagent's Bash and a fresh `claude -p` session's Bash returned the same path [^cc-2.1.357].

## What fails

`digest_text` prints that line only when `shutil.which("switchboard")` finds nothing in the hook's own PATH [^cc-2.1.357]. The hook's PATH does not include the plugin's `bin/`, while the agent's Bash PATH does [^cc-2.1.357]. The agent is then told the CLI is missing when it is not.

Over 15 days of transcripts, 1,944 of 2,426 switchboard calls used the versioned cache path instead of the plain command [^transcripts-15-days].

Inferred: the hook's message caused most of those versioned-path calls. Check: compare the call form in sessions where the hook printed no such line.

## What works

Do not judge the agent's PATH from the hook's own PATH. Tell the agent to run the plain `switchboard` command. Inferred: a versioned cache path goes stale on a plugin update. Check: list the plugin cache after an update and see whether the old versioned directory is removed.

## Why

Cause unconfirmed. Observed: the agent's Bash has the plugin `bin/` on PATH, and the hook's process does not. Why Claude Code starts hooks with a different PATH is not established from this evidence.

## Verify

- none: behaviour of Claude Code itself, not of a file in this repo
