---
type: decision
title: Dual-review posts only worth-raising findings
description: dual-agent-pr-review posts only blocking, non-blocking and unresolved findings as a pending draft; nits and not-worth-raising ones stay in final.md, since low tiers were noise.
tags: [skills, github]
generated: {by: okf-wiki/opus, at: 2026-12-24T02:36:36Z}
verified:
  - {by: okf-wiki/opus, at: 2026-12-23T21:04:01Z, commit: 1d3bc4105f5b}
  - {by: okf-wiki/opus, at: 2026-12-23T21:09:24Z, commit: 1d3bc4105f5b}
  - {by: okf-wiki/opus, at: 2026-12-23T22:57:26Z, commit: b2f1d5cd79a6}
  - {by: okf-wiki/opus, at: 2026-12-24T01:33:42Z, commit: 3fc26b5a3cac}
  - {by: okf-wiki/opus, at: 2026-12-24T02:36:36Z, commit: 05eac80b02a9}
sources:
  - {id: pr115, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/115}
  - {id: audit, resource: "Outcome audit 2026-10-21: 63 comments delivered on 12 PRs in three private repos, outcomes checked against later commits and replies"}
  - {id: replay, resource: "Replay 2026-12-23: the docket rules of 0.5.0 and 0.6.0 applied to the round JSON of 385 stored runs, Oct 4 to Dec 23, outcomes read from each final.md"}
---

# Dual-review posts only worth-raising findings

## Decision

`dual-agent-pr-review` (0.1.16) posts no nits inline. The judge drops a non-blocking finding that nothing today triggers as not worth raising; it, author-deferred findings on a re-review, and findings an existing live thread already covers are not posted. The reviewers argue only what one of them would fix before the merge: rated blocking, or with action `fix-before-merge` (0.5.0 argued only what was rated blocking). So that filter is the judge's alone [^replay]. Since 0.7.0 code applies these rules (`docket.py` who argues what, `review.py` what is posted); the judge decides each finding. The workflow itself never publishes: `finish` leaves a pending draft, and since 0.9.0 `dual-review submit <PR> approve|comment|changes` sends one, only on the user's own word for that PR. Recommend Request changes when the draft has a Blocking or Open-question comment [^pr115], otherwise Approve with comments: since 0.4.0, because the author reads the non-blocking ones and decides before merging.

## Why

The audit found Blocking comments were reliable: 10 of 10 were significant [^audit]. The low tiers were noise: Nit had 0 significant and 8 noise of 16, and authors fixed nits anyway, costing a round. Non-blocking had 5 significant, 20 minor and 5 noise of 30 [^audit]. About 10 comments duplicated an existing bot or human thread, and re-reviews re-posted items the author had already ticketed [^audit]. The user hand-trimmed drafts to blockers, keeping 3 of 11 [^audit].

Arguing every minor finding cost more than it gave. Replayed over 385 stored runs, this rule saves 223 of 564 reconciliation calls and loses 2 findings that Claude rated minor and Codex raised to blocking [^replay].

## Rejected alternatives

- Dropping the upward "broken is blocking" calibration: it is what keeps Blocking at 10 of 10. One real bug was still labelled a nit on one of the audited PRs [^audit].
- Arguing only what is rated blocking (0.5.0): saves 257 calls instead of 223, but loses 6 findings instead of 2. The user chose to keep the 4 [^replay].
- Posting nits in the review body: the body is a short index and must not carry findings.
- Posting a review without a draft: the user asked for drafts always, and sends each with one word (2026-12-23).

## Revisit when

A new audit shows nits or not-worth-raising findings catching real defects, or Blocking precision falls below its current level.

## Verify

- `modules/dual-agent-pr-review/skills/dual-agent-pr-review/scripts/review.py` :: `that keeps it a draft only the user sees`
- `modules/dual-agent-pr-review/skills/dual-agent-pr-review/scripts/docket.py` :: `Only what someone would fix before the merge is argued.`
