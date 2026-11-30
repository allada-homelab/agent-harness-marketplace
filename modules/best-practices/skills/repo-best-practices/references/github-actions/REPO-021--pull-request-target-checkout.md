---
type: Best-Practice Rule
title: Never check out untrusted PR head code inside `pull_request_target` or `workflow_run`
description: Never check out untrusted PR head code inside `pull_request_target` or `workflow_run` workflows.
tags: [ci, supply-chain, permissions]
x-bp-when: github-actions
---

**What.** Do not check out (`ref: ${{ github.event.pull_request.head.sha }}`)
or execute code, scripts, build tools, or workflows from a fork/untrusted
pull request inside a `pull_request_target` or `workflow_run` workflow.

**Why.** Unlike `pull_request` (which runs fork PRs with a read-only token
and no repository secrets), `pull_request_target` and `workflow_run` run in
the context of the **base** repository with write-capable `GITHUB_TOKEN`
and access to repository secrets. Checking out and executing the PR head
(including `npm install`, `pytest`, `pre-commit`, `Makefile`, or a custom
action) gives any fork contributor immediate remote code execution with
full secret exfiltration — the classic "pwn request" vulnerability.
Source: https://docs.github.com/en/actions/reference/security/secure-use.md

**How.** Split untrusted execution from privileged actions across two
workflows:

1. Run build/test/lint on `pull_request` (unprivileged, no secrets) and
   upload a plain data artifact (e.g. a JSON report or coverage summary).
2. If a privileged workflow (`workflow_run`) must post a PR comment or
   label, download only that data artifact, validate/parse it as inert data
   (never execute scripts from it, never check out the PR head), and keep
   permissions minimal (`actions: read` to download the other run's
   artifact, `pull-requests: write` to comment):

```yaml
on:
  workflow_run:
    workflows: ["CI"]
    types: [completed]

permissions: {}

jobs:
  comment:
    if: github.event.workflow_run.event == 'pull_request'
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    permissions:
      actions: read
      pull-requests: write
    steps:
      - uses: actions/download-artifact@<40-char-sha>  # vX.Y.Z
        with:
          github-token: ${{ github.token }}
          run-id: ${{ github.event.workflow_run.id }}
          name: pr-summary
      # Read only parsed JSON fields via env/stdin — never execute PR code or checkout PR head.
```

**When NOT to apply.** Never check out and execute untrusted fork PR code
under `pull_request_target` or `workflow_run`. If a maintainer workflow
genuinely needs to run privileged tests on an external PR, gate it behind a
manual maintainer approval step or protected GitHub Environment
([REPO-022](REPO-022--oidc-federation-environments.md)) after inspecting the exact commit SHA.
