---
type: Best-Practice Rule
title: Pin every third-party GitHub Action and reusable workflow to a full 40-char commit SHA
description: Pin every third-party GitHub Action and reusable workflow to a full 40-char commit SHA with a `# vX.Y.Z` version comment.
tags: [pinning, supply-chain, ci]
x-bp-when: github-actions
---

**What.** Reference every third-party GitHub Action and cross-repo reusable
workflow (`uses: owner/repo@<40-char-sha> # vX.Y.Z`) by its full 40-character
commit SHA, paired with an inline `# vX.Y.Z` comment so humans and
dependency bots ([REPO-002](../hooks-and-bots/REPO-002--dependency-bot-cooldown.md)) can read and
update the pin.

**Why.** Git tags and branches are mutable pointers. In the March 2025
`tj-actions/changed-files` compromise and the March 2026 `aquasecurity/trivy-action`
supply-chain attack (`CVE-2026-33634`), attackers repointed existing version
tags (`@v1`, `@v0.28.0`, etc.) to malicious commits that dumped CI secrets
and runner memory across tens of thousands of repositories. A full 40-char
commit SHA is content-addressed and cannot be silently moved. This is the
canonical supply-chain rule referenced by
[SEC-021](../../../containers-best-practices/references/security-build/SEC-021--pin-scanner-tools.md)
and [UVP-030](../../../uv-best-practices/references/ci/UVP-030--setup-uv-sha-pin.md).

**How.**

```yaml
steps:
  - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
    with:
      persist-credentials: false

  - uses: astral-sh/setup-uv@c18668ad3cf93ea998bef934396af7bb5c839dc7  # v10.2.0
```

Same rule for reusable workflows from another repository:

```yaml
jobs:
  release:
    uses: myorg/shared-workflows/.github/workflows/release.yml@0123456789abcdef0123456789abcdef01234567  # v2.4.0
```

Enforce automatically with `zizmor` ([REPO-009](REPO-009--zizmor-workflow-audit.md)) and pair with
`actions.lock` ([REPO-011](REPO-011--workflow-actions-lock.md)) to cover transitive composite
actions.

**When NOT to apply.** Local actions and reusable workflows within the
*same* repository (`uses: ./.github/actions/...` or
`uses: ./.github/workflows/...`) are already pinned to the checked-out
commit and do not take a SHA.
