---
type: gotcha
title: Actions run with no jobs is missing from PR checks
description: "All PR checks green yet tests never ran: an Actions run with no jobs (waiting for its concurrency group, cancelled there, or awaiting approval) is absent from statusCheckRollup; read actions/runs?head_sha= before merging."
tags: [pr-flow, watch, ci, github-actions]
generated: {by: okf-wiki/unknown, at: 2026-12-23T20:22:53Z}
verified:
  - {by: okf-wiki/unknown, at: 2026-12-23T20:22:39Z, commit: 795af063bee3}
  - {by: okf-wiki/unknown, at: 2026-12-23T20:22:53Z, commit: 795af063bee3}
sources:
  - {id: s1, resource: https://github.com/microsoft/vscode/actions/runs/51321005848, title: run completed with conclusion cancelled and 0 jobs; none of the commit's 65 check-runs names it (read 2026-12-23 via gh api)}
  - {id: s2, resource: https://github.com/aws/aws-cdk/commit/80a5f22faa67cd66b8215eb6e0603a0ac73a41be, title: "9 checks, none failed; 5 pull_request runs completed with action_required that no check named (read 2026-12-23 via gh api)"}
  - {id: s3, resource: modules/pr-flow/skills/pr-flow/pr-flow.py, title: "def silent_runs: the newest runs that have not passed though no listed check says so (pr-flow 0.5.1)"}
  - {id: s4, resource: "pr-flow watch on 0.4.0, observed 2026-12-23 (maintainer session, private repository; no link)", title: classified a head with a run missing from its checks as green}
  - {id: s5, resource: "push run on a main branch without cancel-in-progress, observed 2026-12-23 (maintainer session, private repository; no link)", title: "created 19:35:45 UTC; first job 19:47:49 UTC, when the previous run of its concurrency group ended; until then the commit listed only the other workflow's check"}
  - {id: s7, resource: "https://github.com/microsoft/vscode/actions/runs/48896543019", title: "path BuildFailed, empty name, startup_failure, own workflow_id; 21 such pull_request runs among the newest 50 startup failures of pytorch/pytorch; of 40 microsoft/vscode PR heads with one, 22 have no other pull_request run and still show a passed check, 17 have the real runs; of 31 heads with one only for other events, 4 (3 push, 1 pull_request_target) were merged at that head with every pull_request run passed (read 2026-12-23 via gh api)"}
  - {id: s6, resource: "GitHub Actions service, observed 2026-12-23", title: "version the observations were seen on: GitHub Actions as of 2026-12-23; pr-flow 0.4.0 and 0.5.1"}
---

# Actions run with no jobs is missing from PR checks

## Symptom

Every check listed for a PR head can be green while a workflow run on that commit never ran its jobs (GitHub Actions as of 2026-12-23; pr-flow 0.4.0 and 0.5.1).[^s6] A run with no jobs is absent from `statusCheckRollup`. Observed: a microsoft/vscode run ended `cancelled` with 0 jobs, and none of its commit's 65 check-runs names it.[^s1] An aws/aws-cdk commit had 9 checks, none failed, while 5 `pull_request` runs from a new contributor were `action_required` and no check named them.[^s2] A push run on a main branch without cancel-in-progress showed no check for 12 minutes: created 19:35:45 UTC, its first job began 19:47:49 UTC, when the previous run of its concurrency group ended.[^s5]

## What fails

A run waiting for its concurrency group, cancelled there, or held for a maintainer's approval has no job, so the merge gate sees no failure. pr-flow 0.4.0 `watch` classified such a head as `green`.[^s4]

## What works

- Before a merge on pr-flow 0.4.0, list the head's runs: `gh api "repos/<owner>/<repo>/actions/runs?head_sha=<full sha>" --jq '.workflow_runs[]|"\(.name) \(.status) \(.conclusion)"'`. Key runs by `workflow_id`, not name: two workflow files can share a name.
- From pr-flow 0.5.1, `silent_runs` reads each workflow file's newest run: it waits for one that has not finished or needs an approval, and a cancelled or failed one is `checks-failed`.[^s3]
- Not every run counts the same. GitHub's own Copilot review runs (`dynamic/agents/…`) have a job but are not in the PR's list: leave them out. An empty `startup_failure` run with the path `BuildFailed` means that GitHub could not start the workflows of an event: on 23 of 40 sampled heads with one for `pull_request` no real `pull_request` run exists, on the others there are some, before it or after it. Count it as failed only if its event is `pull_request` and no `pull_request` run of the head has a `path` with `.github/workflows/`. One for `push` or `pull_request_target` also stays on merged heads where every pull_request run passed.[^s7]
- For the other cause of a missing run, see [pr-flow-watch-false-green-on-delayed-ci](./pr-flow-watch-false-green-on-delayed-ci.md).

## Why

Observed: the cancelled run and the approval-held runs above had no jobs, and the rollup named none of them. Inferred: the rollup omits runs with no jobs because it is built from jobs, not runs; confirm by comparing `actions/runs?head_sha=` with `commits/<sha>/check-runs` for a run waiting on its concurrency group.

## Verify

- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `def silent_runs`
