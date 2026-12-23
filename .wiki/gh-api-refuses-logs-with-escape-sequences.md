---
type: gotcha
title: gh api refuses CI job logs that contain terminal escape sequences
description: gh api .../actions/jobs/<id>/logs exits 1 'terminal escape sequences' on most failed CI logs; reading that as no log hides them. Pass --allow-escape-sequences (gh 2.108.0).
tags: [gh, github-actions, ci, pr-flow]
generated: {by: okf-wiki/unknown, at: 2026-12-23T19:04:23Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-23T19:04:23Z, commit: 5bab6e1364b0}
sources:
  - {id: s1, resource: "gh 2.108.0 (2026-12-16) run of gh api repos/<owner>/<repo>/actions/jobs/<id>/logs on 4 real failed CI jobs (3 refused, 1 without colour printed); 24 real failed-job logs read with --allow-escape-sequences", title: "observed: refusal without the flag, read with it"}
  - {id: s2, resource: gh 2.108.0 gh api --help, title: lists --allow-escape-sequences}
  - {id: s3, resource: gh 2.108.0 gh run view --log-failed on a real failed run, title: printed its log without the flag}
  - {id: s4, resource: modules/pr-flow/skills/pr-flow/pr-flow.py job_log (pr-flow 0.3.0), title: passes the flag; retries without it when gh answers unknown flag}
---

# gh api refuses CI job logs that contain terminal escape sequences

## Symptom

`gh api repos/<owner>/<repo>/actions/jobs/<id>/logs` exits 1 with `the response contains terminal escape sequences; pass --allow-escape-sequences to output it anyway`. Code that treats a failed log read as "no log" then sees nothing for the job.[^s1]

## What fails

With gh 2.108.0, 3 of 4 real failed-job logs were refused by the bare call. The fourth had no colour and printed.[^s1]

## What works

Add `--allow-escape-sequences`: all 24 real failed-job logs tried were read.[^s1] `gh api --help` lists the flag.[^s2] `gh run view --log-failed` printed a real failed run's log without it.[^s3]

`pr-flow` 0.3.0 `job_log` passes the flag and retries without it only when gh answers `unknown flag` (an older gh).[^s4]

## Why

Inferred: the colour comes from the runner echoing each `run:` script. Confirm by checking that a refused log holds ANSI escape codes next to its `run:` lines.

## Verify

- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `def job_log`
