---
type: Best-Practice Rule
title: Use OIDC federation and protected GitHub Environments instead of long-lived secrets
description: "Use OIDC short-lived federation (`id-token: write`) and protected GitHub Environments instead of long-lived secrets, isolating build/test from publish/deploy jobs."
tags: [secrets, auth, ci]
x-bp-when: github-actions
---

**What.** Authenticate cloud deploys and package/registry publishing (AWS,
GCP, Azure, PyPI Trusted Publishers, npm, GHCR) using GitHub Actions OIDC
short-lived tokens (`id-token: write`) scoped to a protected GitHub
Environment (`environment: production` / `release`), and separate unprivileged
build/test jobs from publish/deploy jobs.

**Why.** Long-lived static credentials stored as repo-level secrets can be
exfiltrated by any compromised workflow step, never expire on their own,
and require manual rotation. OIDC tokens are minted per job, expire in
minutes, and carry signed claims (`repository`, `ref`, `environment`) that
the receiving cloud or registry verifies. Scoping deployment credentials
to a protected Environment adds branch/tag restrictions and optional
required reviewers, preventing untrusted PR jobs from touching production.

**How.**

```yaml
permissions: {}

jobs:
  build:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          persist-credentials: false
      - run: just build
      - uses: actions/upload-artifact@<40-char-sha>  # vX.Y.Z
        with:
          name: dist
          path: dist/

  publish:
    needs: build
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    environment: release   # restricted to release tags / required reviewers in repo settings
    permissions:
      id-token: write      # OIDC Trusted Publishing — no static API token secret needed
    steps:
      - uses: actions/download-artifact@<40-char-sha>  # vX.Y.Z
        with:
          name: dist
          path: dist/
      - uses: pypa/gh-action-pypi-publish@<40-char-sha>  # vX.Y.Z
```

**When NOT to apply.** Target registries or internal platforms that do not
support OIDC federation yet; in that case, still isolate the publish job,
bind the static secret to a protected GitHub Environment (not a repo-wide
secret), and set a short expiration with a rotation schedule.
