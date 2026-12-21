---
type: Best-Practice Rule
title: Pin `astral-sh/setup-uv` to a commit SHA with the version tag in a comment
description: Pin `astral-sh/setup-uv` to a full 40-char commit SHA with the version tag in a comment, paired with `version:` and pinned runners (`REPO-016`/`REPO-019`).
tags: [pinning, supply-chain, ci]
x-bp-when: ci
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:52.763213Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:52.763213Z", x-bp-against: "setup-uv v10.4.2 (36300bab3f61)"}
sources:
  - {id: "setup-uv-action", resource: "https://github.com/astral-sh/setup-uv/blob/v10.4.2/action.yml"}
---

**What.** When using GitHub Actions, pin `astral-sh/setup-uv` to a full
40-character commit SHA with the version tag in a trailing comment, and
set `version: latest-known` with `require-checksums: true` (UVP-080). For the general GitHub Actions
SHA-pinning rule across all third-party actions and reusable workflows,
see [REPO-019](../../../repo-best-practices/references/github-actions/REPO-019--action-commit-sha-pinning.md).

```yaml
- uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
  with:
    version: latest-known
    require-checksums: true
```

**Why.** This is the uv-specific application of
[REPO-019](../../../repo-best-practices/references/github-actions/REPO-019--action-commit-sha-pinning.md):

1. **Tag immutability isn't enforced.** A maintainer (or an attacker who compromises maintainer credentials) can move a tag like `v9.0.0` to a different commit. Your `@v9.0.0` pin re-resolves to the new commit on the next CI run (`tj-actions/changed-files` in 2025 is the canonical example).
2. **`@main` / `@master` / `@v9` is even worse.** Floating major tags silently pull breaking defaults (for example, `setup-uv` v9 changed `prune-cache` from `true` to `false`, UVP-031).

Pinning to a commit SHA makes the action immutable; the tag comment
keeps human reviewers oriented, and Dependabot / Renovate update the
SHA + comment together.

**How.**

```yaml
# .github/workflows/test.yml
jobs:
  test:
    runs-on: ubuntu-24.04 # pinned runner image (REPO-016)
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
      - uses: astral-sh/setup-uv@36300bab3f61b84e19f32b6bd26b7897f3c7e951 # v10.4.2
        with:
          version: latest-known
          require-checksums: true
          enable-cache: true
          python-version: "3.12"
      - run: uv sync --locked --all-extras --dev
      - run: uv run pytest
```

To get the SHA for a tag:

```bash
# resolve the tag you are pinning (check the releases page for the latest)
gh api repos/astral-sh/setup-uv/git/refs/tags/v9.0.0 \
  --jq '.object.sha'
```

Or in the GitHub UI: click the tag, copy the commit hash. Pair with
versioned runner images
([REPO-016](../../../repo-best-practices/references/github-actions/REPO-016--pinned-runner-image.md))
and a pinned uv version (UVP-080).

**When NOT to apply.** Throwaway personal projects where supply-chain
attack risk is low. Even there, the cost of a SHA pin is one line of
config; the cost of a compromised CI run can be high.
