---
type: Best-Practice Rule
title: Pin `astral-sh/setup-uv` to a commit SHA with the version tag in a comment
description: Pin `astral-sh/setup-uv` to a full 40-char commit SHA with the version tag in a comment, paired with `version:` and pinned runners (`REPO-016`/`REPO-019`).
tags: [pinning, supply-chain, ci]
x-bp-when: ci
---

**What.** When using GitHub Actions, pin `astral-sh/setup-uv` to a full
40-character commit SHA with the version tag in a trailing comment, and
pin `version:` explicitly (UVP-080). For the general GitHub Actions
SHA-pinning rule across all third-party actions and reusable workflows,
see [REPO-019](../../../repo-best-practices/references/github-actions/REPO-019--action-commit-sha-pinning.md).

```yaml
- uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
  with:
    version: "0.13.7"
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
      - uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
        with:
          version: "0.13.7"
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
and an explicit `version:` pin (UVP-080).

**When NOT to apply.** Throwaway personal projects where supply-chain
attack risk is low. Even there, the cost of a SHA pin is one line of
config; the cost of a compromised CI run can be high.
