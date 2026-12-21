---
type: decision
title: rules-sweep --delta slices changelogs by release, not git diff
description: rules-sweep --delta reads a changelog source by release section, not git diff, because upstreams rotate old releases out; a diff shows thousands of false removals.
tags: [rules-sweep, changelog, best-practices-maintainer]
generated: {by: okf-wiki/unknown, at: 2026-12-21T10:05:21Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-21T10:05:21Z, commit: d5ab656f8d14}
sources:
  - {id: s1, resource: https://github.com/astral-sh/uv/commit/53be2a8dd, title: astral-sh/uv 53be2a8dd Archive the 0.12.x changelog (#22095)}
  - {id: s2, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/293, title: "PR #293 Add a delta mode to the rules sweep"}
---

# rules-sweep --delta slices changelogs by release, not git diff

## Decision

`rules-sweep --delta` reads a changelog source as the release sections after the
`upstream.json` base, up to the new ref, found by version headings. It never
diffs the changelog file [^s2].

## Why

observed: uv commit 53be2a8dd moved the 0.12.x notes into `changelogs/0.12.x.md`,
first contained in tag 0.13.1, so uv's `CHANGELOG.md` lost those entries between
0.13.0 and 0.13.1 [^s1].

observed: a diff across that rotation would show thousands of removed lines, so
PR #293 slices by version heading instead [^s2].

observed: `prepare.py --delta` on uv 0.13.8 to 0.14.0 sliced `CHANGELOG.md` lines 3
to 520, ending before `## 0.13.8`; on claude-code v2.1.296 to v2.1.353 it sliced
lines 3 to 5221, ending before `## 2.1.296` [^s2].

## Rejected alternatives

Plain diff of the changelog file: rejected for the rotation reason above [^s2].

## Revisit when

A changelog source uses a heading shape other than `## 0.14.0`, `## [1.14.0] - date`
or `## v0.11.0`; the slicer recognises only those shapes [^s2].

Inferred: a changelog source pinned to `main@<sha>` is not handled; confirm by
running `prepare.py --delta` on such a source.

## Verify

- `modules/best-practices-maintainer/skills/rules-sweep/scripts/prepare.py` :: `releases`
