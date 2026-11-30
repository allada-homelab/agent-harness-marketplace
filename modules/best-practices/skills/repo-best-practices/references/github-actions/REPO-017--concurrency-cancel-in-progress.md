---
type: Best-Practice Rule
title: Cancel superseded CI runs with `concurrency` and `cancel-in-progress`
description: "Add `concurrency` keyed on workflow + ref with `cancel-in-progress: true` to PR/CI workflows; never cancel runs on the default branch, releases, or deploys."
tags: [ci, concurrency]
x-bp-when: github-actions
---

**What.** In CI workflows triggered by `pull_request` or topic-branch
pushes, declare a workflow-level `concurrency` group keyed on workflow and
ref, with `cancel-in-progress: true` for PR runs only.

**Why.** Without `concurrency`, rapid pushes to a PR leave stale runs
consuming runners and queueing behind each other. Cancelling superseded PR
runs returns feedback faster and cuts wasted runner minutes. Conversely,
cancelling runs on the default branch or deploys leaves commits without
check results or half-applied releases. Note that even with
`cancel-in-progress: false`, GitHub keeps **at most one pending run** per
concurrency group: if run #1 is in progress and run #2 is pending, pushing
run #3 cancels pending run #2 and replaces it in the queue.

**How.**

```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  # Cancel superseded PR runs; queue (never cancel in-progress) on main/releases.
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

**When NOT to apply.** Never set `cancel-in-progress: true` on the default
branch, tag/release workflows, deploys, or database migrations. On high-churn
default branches where every single commit must be verified without
skipping intermediate queued runs, omit `concurrency` on `push` to `main`
(or key the group on `${{ github.run_id }}` for `main`) because a fixed
group keeps at most one pending run.
