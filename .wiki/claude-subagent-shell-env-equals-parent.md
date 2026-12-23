---
type: gotcha
title: Subagent Bash shell has the parent's session env
description: A subagent's Bash shell carries the parent's CLAUDE_CODE_SESSION_ID and SWITCHBOARD_SESSION_ID, so a CLI run there cannot tell subagent from parent; a hook must pass agent_id on.
tags: [modules]
generated: {by: okf-wiki/unknown, at: 2026-12-23T17:54:28Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-23T15:33:13Z, commit: 06f1209379c8}
  - {by: okf-wiki/unknown, at: 2026-12-23T17:54:28Z, commit: a0a40f804eec}
sources:
  - {id: cc-2.1.357-env, resource: "Claude Code 2.1.357, observed 2026-12-23: CLAUDE*, SWITCHBOARD* and AI_AGENT variables printed in a main session and in a subagent it started (token, key, secret and oauth names left out)"}
  - {id: switchboard-pre-tool, resource: "switchboard 0.17.0 modules/switchboard/skills/switchboard/switchboard.py: my_agent, the pre-tool branch that returns updatedInput, and try_acquire"}
---

# Subagent Bash shell has the parent's session env

## Symptom

A CLI run from a subagent's Bash cannot tell that it is a subagent. The subagent's environment carries the same session identifiers as its parent [^cc-2.1.357-env].

## What fails

In a main session and in a subagent it started, the `CLAUDE*`, `SWITCHBOARD*` and `AI_AGENT` variables had identical values, except `CLAUDE_EFFORT` [^cc-2.1.357-env]. `CLAUDE_CODE_SESSION_ID`, `CLAUDE_PID` and `SWITCHBOARD_SESSION_ID` matched [^cc-2.1.357-env].

## What works

Hook input JSON carries `agent_id` and `agent_type`; the environment does not. switchboard's pre-tool hook puts `export SWITCHBOARD_AGENT=<session>:<agent id>:<type>;` in front of a subagent's Bash command that mentions `switchboard`, by returning `updatedInput`, and `my_agent` reads it back [^switchboard-pre-tool]. It ignores a value whose session is not its own, because a nested session inherits the variable [^switchboard-pre-tool].

With that, `try_acquire` tells three cases apart: a lease the parent session holds covers its subagents, a subagent's own lease is its own, and a sibling's is held by someone else [^switchboard-pre-tool]. Before 0.16.0 every subagent counted as its parent.

## Why

Cause unconfirmed. Observed: the environment is the same, and the hook input carries `agent_id`. Why the subagent inherits the parent's session variables is not established from this evidence.

## Verify

- `modules/switchboard/skills/switchboard/switchboard.py` :: `def my_agent`
