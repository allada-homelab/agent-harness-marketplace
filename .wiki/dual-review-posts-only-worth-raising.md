---
type: decision
title: Dual-review posts only worth-raising findings
description: dual-agent-pr-review posts only blocking, non-blocking and unresolved findings as a pending draft; nits and not-worth-raising ones stay in final.md, since low tiers were noise.
tags: [skills, github]
generated: {by: okf-wiki/opus, at: 2026-12-23T21:09:24Z}
verified:
  - {by: okf-wiki/haiku, at: 2026-10-21T12:26:59Z, commit: cf48a38493be}
  - {by: okf-wiki/opus, at: 2026-10-21T12:27:19Z, commit: cf48a38493be}
  - {by: okf-wiki/opus, at: 2026-10-21T12:27:53Z, commit: 14857723fa51}
  - {by: okf-wiki/opus, at: 2026-12-23T21:04:01Z, commit: 1d3bc4105f5b}
  - {by: okf-wiki/opus, at: 2026-12-23T21:09:24Z, commit: 1d3bc4105f5b}
sources:
  - {id: pr115, resource: https://github.com/allada-homelab/agent-harness-marketplace/pull/115}
  - {id: audit, resource: "Outcome audit 2026-10-21: 63 comments delivered on 12 PRs in three private repos, outcomes checked against later commits and replies"}
  - {id: replay, resource: "Replay 2026-12-23: the 0.5.0 docket rule applied to the round JSON of 385 stored runs, Oct 4 to Dec 23, outcomes read from each final.md"}
---

# Dual-review posts only worth-raising findings

## Decision

`dual-agent-pr-review` (0.1.16) posts no nits inline. The judge drops a non-blocking finding that nothing today triggers as not worth raising; it, author-deferred findings on a re-review, and findings an existing live thread already covers are not posted. Since 0.5.0 the reviewers argue only what one of them rates blocking, so that filter is the judge's alone [^replay]. Every review stays a pending draft; nothing is submitted by the workflow. Recommend Request changes when the draft has a Blocking or Open-question comment [^pr115], otherwise Approve with comments: since 0.4.0, because the author reads the non-blocking ones and decides before merging.

## Why

The audit found Blocking comments were reliable: 10 of 10 were significant [^audit]. The low tiers were noise: Nit had 0 significant and 8 noise of 16, and authors fixed nits anyway, costing a round. Non-blocking had 5 significant, 20 minor and 5 noise of 30 [^audit]. About 10 comments duplicated an existing bot or human thread, and re-reviews re-posted items the author had already ticketed [^audit]. The user hand-trimmed drafts to blockers, keeping 3 of 11 [^audit].

Arguing the minor findings cost more than it gave: replayed over 385 stored runs, the 0.5.0 rule saves 257 of 564 reconciliation calls. It would have lost 6 findings that Claude rated minor and Codex raised to blocking; 4 of them had action `fix-before-merge`, so the judge reads those first [^replay].

## Rejected alternatives

- Dropping the upward "broken is blocking" calibration: it is what keeps Blocking at 10 of 10. One real bug was still labelled a nit on one of the audited PRs [^audit].
- Arguing minor findings with action `fix-before-merge` too: saves 223 calls instead of 257 and keeps 4 of the 6. Open to the user, not taken [^replay].
- Posting nits in the review body: the body is a short index and must not carry findings.
- Keeping a direct submit path: the user asked for drafts always.

## Revisit when

A new audit shows nits or not-worth-raising findings catching real defects, or Blocking precision falls below its current level.

## Verify

- `modules/dual-agent-pr-review/skills/dual-agent-pr-review/WORKFLOW.md` :: `Always a draft`
- `modules/dual-agent-pr-review/skills/dual-agent-pr-review/WORKFLOW.md` :: `Only what someone rates blocking is argued.`
