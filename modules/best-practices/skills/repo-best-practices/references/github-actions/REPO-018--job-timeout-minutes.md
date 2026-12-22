---
type: Best-Practice Rule
title: Set `timeout-minutes` on every job
description: Set `timeout-minutes` on every job (2–3× normal runtime); the default is 360, so a hung step holds the runner for 6 hours.
tags: [timeouts, ci, resource-limits]
x-bp-when: github-actions
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:00.455741Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:00.455741Z", x-bp-against: "GitHub docs reusable workflows"}
sources:
  - {id: "reusing-workflows", resource: "https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations"}
---

**What.** Give every job an explicit `timeout-minutes`, roughly 2–3× its
normal runtime, so a hung step fails fast instead of stalling for 6 hours.

**Why.** GitHub Actions defaults `timeout-minutes` to `360` (6 hours). A
deadlocked test, interactive prompt, or stalled network call holds both the
runner and its concurrency group slot ([REPO-017](REPO-017--concurrency-cancel-in-progress.md)) for 6 hours,
burning billed minutes while showing as "running".

**How.**

```yaml
jobs:
  check:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
```

**When NOT to apply.** A job that calls a reusable workflow (`uses:` at job
level) cannot take `timeout-minutes`; set it on the jobs inside the called
workflow instead
([supported keywords](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations)).
Otherwise never omit `timeout-minutes` on CI jobs; long-running
builds or soak tests should set a realistic ceiling above their normal
duration rather than inheriting the 360-minute default. Add step-level
`timeout-minutes` for an individual flaky or network-bound step.
