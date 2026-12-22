---
type: gotcha
title: pr-flow watch false-green on delayed CI
description: "pr-flow watch 'no CI applies' false green: pr-flow 0.2.56 misread workflow triggers GitHub runs; an unreadable workflow must count as running, since GitHub runs pull_request from the merge commit."
tags: [pr-flow, watch, ci, github-actions, delayed]
generated: {by: okf-wiki/unknown, at: 2026-12-21T16:29:11Z}
verified:
  - {by: okf-wiki/haiku, at: 2026-10-05T15:44:10Z, commit: 362cf7244be5}
  - {by: okf-wiki/opus, at: 2026-11-11T13:35:37Z, commit: be1798bb4cf1}
  - {by: okf-wiki/deepseek, at: 2026-12-06T17:32:18Z, commit: 4b976bf801a0}
  - {by: okf-wiki/unknown, at: 2026-12-21T16:28:59Z, commit: 509ee7f04ba8}
  - {by: okf-wiki/unknown, at: 2026-12-21T16:29:11Z, commit: 509ee7f04ba8}
sources:
  - {id: s1, resource: .github/workflows/ci.yml, title: pull_request trigger with no paths filter means all PRs invoke CI}
  - {id: s2, resource: PR https://github.com/allada-homelab/agent-harness-marketplace/pull/81 (2026-10-05), title: watch reported 'no CI applies' green after 35s while pull_request run appeared ~10 min later}
  - {id: s3, resource: maintainer dotfiles PRs 661 and 662 (private repo; 2026-11-10), title: watch --merge merged before CI ran and PR 662 never got a pull_request run}
  - {id: s4, resource: https://docs.github.com/en/actions/reference/security/securely-using-pull_request_target, title: pull_request runs the workflow from the merge commit; pull_request_target from the default branch (read 2026-12-21)}
  - {id: s5, resource: https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax, title: "Git diff comparisons: two-dot diffs for pushes, three-dot for PRs; over 1,000 commits or a timed-out diff always runs; files past 3,000 never match (read 2026-12-21)"}
  - {id: s6, resource: PR https://github.com/allada-homelab/agent-harness-marketplace/pull/326 (open 2026-12-21), title: pr-flow 0.2.57 reads every workflow copy and treats unknown triggers as running}
  - {id: s7, resource: pr-flow 0.2.56 at main 5261d56, title: "reproduction of workflow_events, _event_runs and ci_workflow on 2026-12-21: parser misses on triggers and YAML forms GitHub runs"}
---

# pr-flow watch false-green on delayed CI

## Symptom

Right after `pr-flow open`, `pr-flow watch` printed `no workflow run exists for this head after 35s and GitHub reports it mergeable; no CI applies to this PR, treating as green`, then `pr-flow: watch green <url>`, exit 0. githubstatus showed Actions operational. The pull_request run (check + smoke) appeared roughly 10 minutes later and passed.[^s2]

## What fails

Before pr-flow 0.2.22, zero Actions runs after `--no-runs-confirm` seconds counted as a verified no-CI green, and `--merge` acted on it. Here every `pull_request` runs with no paths filter,[^s1] so zero runs only meant GitHub had not dispatched yet. It merged a dotfiles PR before its CI ran on 2026-11-10, and called the next one green while GitHub never fired its `pull_request` event.[^s3]

From 0.2.22 the shortcut depends on pr-flow predicting from the workflow files whether any workflow runs on the head. On pr-flow 0.2.56 that prediction misses real runs for: a base-only workflow; a `push` `paths:` filter widened by a sync; block lists; `on:` with `- push` at column 0; `[0-9]` ranges, `\+` escapes, anchors, tags, block scalars, `<<:` keys, multi-line flow lists; `pull_request_review`.[^s7]

## GitHub's rules (durable)

- `pull_request` runs the workflow file from the merge commit of the PR. `pull_request_target` takes the workflow from the base repository's default branch.[^s4]
- Changed files for a push come from a two-dot diff; for a PR, a three-dot diff. A push over 1,000 commits, or a diff that times out, always runs the workflow. Files past the first 3,000 never match a path filter.[^s5]

## What works

- **Fixed in pr-flow 0.2.22:** watch reads `.github/workflows/` first; if any workflow runs on every pull request, it skips the no-runs shortcut, waits out `--no-checks-grace`, and `--merge` refuses the unverified green.
- **pr-flow 0.2.57 (PR 326, open when read):** reads every workflow copy; reads only plain or quoted scalars and one-line `[...]` lists; treats any other shape and a push path filter as running; caches per head.[^s6] Until it merges, 0.2.56 can still false-green on the shapes above.
- **On an older pin, or when the event never fires:** confirm with `gh pr checks <n>` before merging, and start CI with `gh workflow run <workflow> --ref <branch>`; once checks show up, a fresh `pr-flow watch --merge` merges on real green.[^s2]

## Why

GitHub dispatches `pull_request` and `push` workflow runs asynchronously, and the dispatch delay can be minutes even with no reported incident. The merge's `push` run on main, which cuts the release tag, was delayed the same way that day. pr-flow's no-runs heuristic suits repos whose workflows are paths-filtered, but this repo's CI has no filter.[^s1]

## Verify

- `.github/workflows/ci.yml` :: `pull_request`
- `modules/pr-flow/skills/pr-flow/pr-flow.py` :: `def ci_workflow`
