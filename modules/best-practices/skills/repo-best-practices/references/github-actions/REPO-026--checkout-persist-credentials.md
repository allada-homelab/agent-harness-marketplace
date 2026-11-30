---
type: Best-Practice Rule
title: "Set `persist-credentials: false` on `actions/checkout` unless a step pushes"
description: "Set `persist-credentials: false` on `actions/checkout` unless a later step explicitly pushes to the repository."
tags: [secrets, ci, least-privilege]
x-bp-when: github-actions
---

**What.** Pass `persist-credentials: false` on every `actions/checkout`
step unless a subsequent step in the same job explicitly pushes commits or
tags back to the repository.

**Why.** By default, `actions/checkout` writes the job's `GITHUB_TOKEN` (or
custom PAT) into `.git/config` as an `extraheader` that remains readable on
disk for every later step, test runner, or compromised dependency build
script in the job. Setting `persist-credentials: false` strips that
credential immediately after checkout so arbitrary code executed during
build/test cannot trivially authenticate git pushes with it.

**How.**

```yaml
steps:
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
    with:
      persist-credentials: false
```

Enforce across all workflows with `zizmor` ([REPO-009](REPO-009--zizmor-workflow-audit.md)), which
flags missing `persist-credentials: false` under `artipacked`.

**When NOT to apply.** A dedicated release or automation job that checks
out the repo specifically to `git push` commits or tags; isolate that push
into its own minimal job with `contents: write` rather than leaving
credentials persisted during untrusted build/test steps.
