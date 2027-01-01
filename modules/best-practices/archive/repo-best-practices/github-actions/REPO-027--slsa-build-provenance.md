---
type: Best-Practice Rule
title: Attach immutable SLSA build provenance attestations to released artifacts
description: Attach immutable SLSA build provenance attestations (`actions/attest-build-provenance`) to released artifacts.
tags: [supply-chain, publishing]
x-bp-when: github-actions
---

**What.** Generate and attach signed SLSA build provenance attestations to
released binaries, packages, or container images using
`actions/attest-build-provenance` with `attestations: write` and
`id-token: write`.

**Why.** A checksum file uploaded alongside a release only proves the
artifact was not corrupted in transit; it does not prove *which* commit and
workflow built it. Signed Sigstore/SLSA provenance ties the artifact's
SHA-256 digest cryptographically to the exact source repository, commit SHA,
and GitHub Actions workflow ref, letting downstream consumers verify origin
with `gh attestation verify`.

**How.**

```yaml
jobs:
  release:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: write        # upload release assets
      id-token: write        # Sigstore OIDC signing
      attestations: write    # store provenance attestation on GitHub
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          persist-credentials: false
      - run: just build-release
      - name: Attest build provenance
        uses: actions/attest-build-provenance@<40-char-sha>  # vX.Y.Z
        with:
          subject-path: "dist/*"
```

Consumers verify downloaded artifacts with:

```bash
gh attestation verify dist/mytool-linux-amd64.tar.gz --owner OWNER
```

For container images built with Buildx, also see `BUILDX-013` in
[`containers-best-practices`](../../../containers-best-practices/references/buildx/BUILDX-013--build-push-action-context.md)
(registry compatibility caveats for OCI attestations).

**When NOT to apply.** Internal-only CI runs that never publish release
artifacts, or private repositories on plans without GitHub Artifact
Attestations enabled.
