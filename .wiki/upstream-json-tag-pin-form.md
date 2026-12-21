---
type: gotcha
title: Pin tagged upstream sources as bare release, not v<tag>@<sha>
description: "rules.py pins prints `?  moved` for a tagged source pinned as `v0.1.78@<sha>`: pin the bare release `0.1.78` with tag_prefix \"v\", because the @ form is read as a branch."
tags: [best-practices, best-practices-maintainer]
generated: {by: okf-wiki/unknown, at: 2026-12-21T14:59:57Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-21T14:59:57Z, commit: 8d626c3b3b69}
sources:
  - {id: s1, resource: modules/best-practices/tools/rules.py, title: "BRANCH_RE and latest(): the @sha form is matched as a branch before tags"}
  - {id: s2, resource: modules/best-practices-maintainer/skills/rules-sweep/scripts/prepare.py, title: prepare.py base = prefix + release for --delta}
  - {id: s3, resource: modules/best-practices/skills/containers-best-practices/upstream.json, title: cargo-chef entry pinned as bare release with tag_prefix v}
---

# Pin tagged upstream sources as bare release, not v<tag>@<sha>

## Symptom

`tools/rules.py pins containers-best-practices` printed `v0.1.78@dd01a86  ?  moved` for the LukeMathWalker/cargo-chef source, whose upstream.json entry was `"checked": "v0.1.78@dd01a86"`.[^s1]

## What fails

The `name@sha` form is matched as a branch. `ls-remote` looked for `refs/heads/v0.1.78`, found none, so the head is `?` and the pin reads as moved.[^s1]

## What works

Pin the bare release: `"checked": "0.1.78"` with `"tag_prefix": "v"`. The same command then printed `0.1.78  0.1.78  current`.[^s1][^s3] `prepare.py --delta` builds the base as `prefix + release`, so this form serves both readers; a later `--delta` dry run skipped no source.[^s2]

## Why

`BRANCH_RE` (`^([\w./-]+)@([0-9a-f]{7,40})$`) is tested before the tag branch in `latest()`, so `v0.1.78@dd01a86` never reaches the tag comparison. A release pin is compared against tags with `tag_prefix` applied.[^s1]

## Verify

- `modules/best-practices/tools/rules.py` :: `BRANCH_RE = re.compile(r"^([\w./-]+)@([0-9a-f]{7,40})$")`
