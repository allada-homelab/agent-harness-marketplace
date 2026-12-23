---
type: gotcha
title: gh event listen is a hint to look again, not a verdict
description: "gh event listen on a PR only hints when to look again: several changes send no event, so keep a slow poll and read the PR for every verdict."
tags: [pr-flow, watch, github]
triggers:
  commands: [gh event listen]
generated: {by: okf-wiki/unknown, at: 2026-12-23T22:43:25Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-23T22:43:25Z, commit: 20e74afc6076}
sources:
  - {id: pr-366, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/366}
  - {id: events-code, resource: "modules/pr-flow/skills/pr-flow/pr-flow.py :: class Events"}
  - {id: gh-cli, resource: "gh 2.108.0 (2026-12-16): gh event listen"}
  - {id: watch-run, resource: "pr-flow watch 0.6.0 on an open PR, 2026-12-23"}
---

# gh event listen is a hint to look again, not a verdict

## Symptom

`gh event listen` attaches to an open PR and then reports nothing for long stretches. On 2026-12-23, `pr-flow watch` 0.6.0 attached, and its next line read "next poll in 180s, or when GitHub reports a change". [^watch-run] Seen on gh 2.108.0. [^gh-cli]

## What fails

Several changes send no event: a commit status, GitHub's default CodeQL setup, a required check that has not reported yet, and a failed job while its workflow run still goes on (the event comes only when the whole run has ended). [^pr-366] Events arrive in groups, and right after a push the PR lists no check yet, so a read at once can miss it. [^events-code]

## What works

Treat each event as a reason to read the PR, never as the verdict. Keep a slow poll beside the listener: `pr-flow` reads every 180 seconds while events are expected, and every 15 to 60 seconds for changes that send none. Wait a few seconds after an event before reading. [^events-code] [^pr-366]

## Why

A listener costs 2 REST points to start and no GraphQL points. [^pr-366] GitHub keeps one subscription per PR and set of event types for 24 hours, and an account gets 100, so always request the same set of types. A review sends an event for each of its comments. The child process must be killed when the parent ends by a signal; after a SIGKILL of the parent, `--timeout` is the only thing that ends it. [^events-code]

Inferred: events arrive about 1 to 2 seconds after the change, from PR 366's one-day measurement; confirm by timing a listener against a check suite's end on a live PR.

## Verify

- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `class Events`
