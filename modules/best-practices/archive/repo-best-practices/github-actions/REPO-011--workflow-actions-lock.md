---
type: Best-Practice Rule
title: Lock workflow dependencies in `.github/workflows/actions.lock` and verify it in CI
description: Commit a workflow dependency lockfile (`gh actions-lock`) and run `gh actions-lock --verify` in CI.
tags: [lockfile, supply-chain, ci]
x-bp-when: github-actions
x-bp-requires: gh-actions-lock>=0.2 (preview)
generated: {by: "process:defect-fix", at: "2026-12-21T13:29:13.318623Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T13:29:13.318623Z", x-bp-against: "GitHub Docs workflow dependency lockfiles (2026-12-21)"}
---

**What.** Generate a workflow dependency lockfile with the
`gh actions-lock` CLI extension and commit it. It pins every action your
workflows use — transitive actions included — to a commit SHA and records
the source repository's numeric identity. A CI job runs
`gh actions-lock --verify` on every pull request, and `CODEOWNERS`
([REPO-008](../hooks-and-bots/REPO-008--codeowners-review-routing.md)) owns the lockfile. The feature
is in public preview.

**Why.** Direct SHA pins ([REPO-019](REPO-019--action-commit-sha-pinning.md)) protect actions referenced
directly in your workflow files, but an action can still call nested
composite actions by mutable tag. The lockfile pins transitive actions as
well and checks repository identity at job start.
Source: https://docs.github.com/en/actions/concepts/security/workflow-dependency-lockfiles.md

> A workflow dependency lockfile pins a commit SHA to every action your workflows depend on, including transitive dependencies.

**How.**

```bash
gh extension install github/gh-actions-lock
gh actions-lock      # pin every resolvable action; rerun after changing any `uses:`
git add .github/workflows/
```

```yaml
# .github/workflows/verify-lockfile.yml: fails when actions.lock is stale or a pin fails verification
name: Verify actions.lock

on:
  pull_request:
    paths:
      - ".github/workflows/**"
  push:
    branches: [main]

permissions: {}

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

jobs:
  verify:
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    permissions:
      contents: read
    env:
      GH_TOKEN: ${{ github.token }}
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          persist-credentials: false
      # Avoid mutable tags; pin to an immutable commit SHA (or download a SHA-256-verified
      # release binary from github/gh-actions-lock releases when --pin requires a tag).
      - run: |
          gh extension install github/gh-actions-lock --pin <40-char-commit-sha>
          gh actions-lock --verify
```

Dependabot ([REPO-002](../hooks-and-bots/REPO-002--dependency-bot-cooldown.md)) regenerates matching
lockfile entries on action bumps. Never edit `actions.lock` by hand. For a
local offline coverage check, run `gh actions-lock --verify-local --no-fix`.
Once every workflow is onboarded, the **Require lockfile** policy blocks
runs of targeted workflows that lack a lockfile.

**When NOT to apply.** GitHub Enterprise Server, which the extension does
not support. While the feature is in preview, keep [REPO-019](REPO-019--action-commit-sha-pinning.md)'s
full-SHA pins as well. The lockfile does not lock reusable workflows called
from another repository (that repository's own lockfile covers them) or
container images.
