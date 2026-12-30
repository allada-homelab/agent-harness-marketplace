---
type: gotcha
title: bin/check.sh red locally from DUAL_REVIEW_PEER or TZ
description: bin/check.sh fails on a developer machine when DUAL_REVIEW_PEER is set or TZ is not UTC; run it as TZ=UTC env -u DUAL_REVIEW_PEER bin/check.sh, because the tests read both.
tags: [check-sh, testing]
triggers:
  commands: [bin/check.sh]
generated: {by: okf-wiki/opus, at: 2026-12-26T21:01:10Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-26T21:00:47Z, commit: 913cddeac1c6}
  - {by: okf-wiki/opus, at: 2026-12-26T21:01:10Z, commit: 913cddeac1c6}
sources:
  - {resource: "origin/main 913cddea local runs, 2026-12-26 (bin/check.sh, review_prepare suite)", id: s1}
  - {resource: origin/main 913cddea modules/dual-agent-pr-review/test/review_prepare.sh and modules/software-factory/test/test_software_factory_board.py, id: s2}
---

# bin/check.sh red locally from DUAL_REVIEW_PEER or TZ

## Symptom

`bin/check.sh` fails on a developer machine when the shell sets `DUAL_REVIEW_PEER` or a time zone other than UTC [^s1].

## What fails

With `DUAL_REVIEW_PEER` set and the time zone US Eastern, `test_review_prepare_suite` reports 75 passed and 7 failed, all about Codex ("299 changed lines spare the Codex limit" and so on) [^s1]. Two software-factory board tests, `test_its_first_line_says_that_everything_is_paused` and `test_items_of_an_old_or_failed_read_are_shown_with_a_line_that_says_so`, fail without `TZ` [^s1].

## What works

`env -u DUAL_REVIEW_PEER` alone gives 82 passed and 0 failed for the review_prepare script [^s1]. `TZ=UTC` makes both software-factory tests pass [^s1]. Inferred: `TZ=UTC env -u DUAL_REVIEW_PEER bin/check.sh` passes the whole gate; the combined run is not yet confirmed, so run it on origin/main to check.

## Why

`test/review_prepare.sh` sets `DUAL_REVIEW_CONFIG` and `HOME` for its sandbox and unsets `XDG_CONFIG_HOME`, but not `DUAL_REVIEW_PEER`, which `settings.py` still honours as the old way to choose reviewers [^s2]. `test_dual_review_command.py` removes it; the review_prepare suite does not [^s2]. The software-factory tests compare against a clock time written in UTC ("since 12-24 15:43", while the run printed 10:43) [^s2]. The lasting fix belongs in the tests, and it is not done yet.

## Verify

- `modules/dual-agent-pr-review/test/review_prepare.sh` :: `export DUAL_REVIEW_CONFIG="$HOME"`
- `modules/software-factory/test/test_software_factory_board.py` :: `Everything is paused since 12-24 15:43`
