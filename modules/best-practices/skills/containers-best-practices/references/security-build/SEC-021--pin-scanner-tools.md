---
type: Best-Practice Rule
title: Pin third-party scanner/tool images by digest and CI Actions by commit SHA
description: Pin third-party scanner/tool images by digest and CI Actions by commit SHA — floating tags get hijacked (Trivy supply-chain compromise, CVE-2026-33634).
tags: [pinning, supply-chain, ci]
x-bp-when: ci-build
---

**What.** Pin every third-party security scanner or build tool you pull
(Trivy, Grype, Docker Scout, syft/cosign images) by `@sha256:` digest,
and pin every GitHub Action by a full commit SHA — not a floating
`@v0` / `:latest` tag (see [REPO-019](../../../repo-best-practices/references/github-actions/REPO-019--action-commit-sha-pinning.md)
for the canonical GitHub Actions SHA-pinning rule).

**Why.** In the March 2026 Trivy supply-chain compromise
([CVE-2026-33634 / GHSA-69fq-xp46-6x23](https://github.com/advisories/GHSA-69fq-xp46-6x23),
critical), attackers force-pushed 76 of 77 `aquasecurity/trivy-action`
tags and every `setup-trivy` tag to a credential stealer, and published
malicious `trivy` 0.69.4 binaries/images plus `aquasec/trivy:0.69.5`/`0.69.6`
images — anyone tracking a moving tag ran it. Fixed: `trivy-action`
≥0.35.0, `setup-trivy` ≥0.2.6; the last clean `trivy` before the
incident was 0.69.3. A mutable tag means an upstream compromise
runs *your* CI with *your* registry and cloud credentials in scope.
Pinning a digest/SHA makes the artifact immutable and the supply chain
auditable.

**How.**

```yaml
# pin the action by commit SHA, not @v0
- uses: aquasecurity/trivy-action@ed142fd0673e97e23eac54620cfb913e5ce36c25 # v0.36.0
# pin scanner images by digest
  with:
    image-ref: 'myapp@sha256:...'
```

```bash
trivy image --db-repository ghcr.io/aquasecurity/trivy-db myapp@sha256:...
```

Let Dependabot/Renovate bump the pinned SHA with a version comment so you
still get updates — just reviewed ones.

**When NOT to apply.** Throwaway local ad-hoc scans on a developer
machine can float tags. Anything in CI, or anything with credentials in
scope, pins.
