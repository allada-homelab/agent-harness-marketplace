---
type: Best-Practice Rule
title: "Workflows start from `permissions: {}` and each job requests only the `GITHUB_TOKEN` scopes it needs"
description: "Start workflows from `permissions: {}` and grant each job only the `GITHUB_TOKEN` scopes it needs."
tags: [permissions, least-privilege, ci]
x-bp-when: github-actions
---

**What.** Declare workflow-level `permissions: {}` to drop all default
`GITHUB_TOKEN` scopes, then grant each job only the minimum scopes it
requires (for example `contents: read`).

**Why.** Repository defaults can grant broad read/write scopes to every job
and every third-party action step inside it. Starting from an empty scope
set ensures a compromised or buggy step cannot push commits, create
releases, or alter PRs unless that specific job explicitly requested that
permission.
Source: https://docs.github.com/en/actions/reference/security/secure-use.md

> It's good security practice to set the default permission for the `GITHUB_TOKEN` to read access only for repository contents. The permissions can then be increased, as required, for individual jobs within the workflow file.

**How.**

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:

# Least privilege: nothing by default; each job asks for only what it needs.
permissions: {}

concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

jobs:
  check:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          persist-credentials: false
      - run: just check
```

**When NOT to apply.** Never omit `permissions: {}` on a GitHub Actions
workflow; a job that legitimately needs write access (publishing a release,
commenting on a PR, uploading SARIF) declares that single scope on that
single job.
