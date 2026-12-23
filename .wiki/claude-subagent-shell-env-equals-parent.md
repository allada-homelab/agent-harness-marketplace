---
type: gotcha
title: Subagent Bash shell has the parent's session env
description: A subagent's Bash shell carries the parent's CLAUDE_CODE_SESSION_ID and SWITCHBOARD_SESSION_ID, so a CLI run there cannot tell subagent from parent; the lease effect is inferred.
tags: [modules]
generated: {by: okf-wiki/unknown, at: 2026-12-23T15:33:13Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-23T15:33:13Z, commit: 06f1209379c8}
sources:
  - {id: cc-2.1.357-env, resource: "Claude Code 2.1.357, observed 2026-12-23: CLAUDE*, SWITCHBOARD* and AI_AGENT variables printed in a main session and in a subagent it started (token, key, secret and oauth names left out)"}
  - {id: switchboard-post-tool-hook, resource: "switchboard 0.11.0 modules/switchboard/skills/switchboard/switchboard.py: post-tool hook reads agent_id from hook input JSON; try_acquire returns already-yours when the holder equals the calling session id"}
---

# Subagent Bash shell has the parent's session env

## Symptom

A CLI run from a subagent's Bash cannot tell that it is a subagent. The subagent's environment carries the same session identifiers as its parent [^cc-2.1.357-env].

## What fails

In a main session and in a subagent it started, the `CLAUDE*`, `SWITCHBOARD*` and `AI_AGENT` variables had identical values, except `CLAUDE_EFFORT` [^cc-2.1.357-env]. `CLAUDE_CODE_SESSION_ID`, `CLAUDE_PID` and `SWITCHBOARD_SESSION_ID` matched [^cc-2.1.357-env].

`try_acquire` answers "already yours" when the lease holder equals the calling session id [^switchboard-post-tool-hook].

Inferred: a subagent therefore treats a lease its parent holds as its own. Check: take a lease in a parent session, then call `try_acquire` from a subagent's Bash and see whether it reports "already yours".

## What works

The post-tool hook reads `agent_id` from the hook's input JSON, and that is where a subagent can be told apart [^switchboard-post-tool-hook]. The environment does not carry it [^cc-2.1.357-env].

## Why

Cause unconfirmed. Observed: the environment is the same, and the hook input carries `agent_id`. Why the subagent inherits the parent's session variables is not established from this evidence.

## Verify

- `modules/switchboard/skills/switchboard/switchboard.py` :: `def my_session_id`
