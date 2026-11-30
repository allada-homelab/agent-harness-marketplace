---
type: Best-Practice Rule
title: Pin the Docker GitHub Actions by commit SHA, and the Buildx/BuildKit they install
description: "Pin the Docker GitHub Actions (`setup-buildx-action@v4`, `build-push-action@v7`, `bake-action@v7`) by commit SHA. The SHA does not pin the toolchain, so also pin Buildx (`version:`) and BuildKit (`driver-opts: image=moby/buildkit:<tag>`) when the build depends on a minimum feature version."
tags: [pinning, supply-chain, ci]
x-bp-when: ci-build
---

**What.** Pin `docker/setup-buildx-action`, `docker/build-push-action`,
and `docker/bake-action` (current majors v4 / v7 / v7) to a full commit
SHA, not a floating `@v7` tag. The action SHA pins only the action: by
default `setup-buildx-action` installs the latest Buildx and the latest
BuildKit release. When the build depends on a minimum feature version
(BUILDX-011 build policies, `reset=true` local cache export in BUILDX-001,
OCI-artifact attestations in BUILDX-008), also pin Buildx with
`version:` and BuildKit with `driver-opts: image=moby/buildkit:<tag>`.

**Why.** A version tag is mutable — a compromised or hijacked tag runs
attacker-controlled code in your build with registry credentials in
scope (the same supply-chain class as SEC-021). Pinning the SHA makes the
action immutable and auditable. Older majors also predate
`SOURCE_DATE_EPOCH` injection (DOCKER-030) and default attestations, so
the pin doubles as a floor.

**How.**

```yaml
- uses: docker/setup-buildx-action@f87e5991a6d7451dcb8d9637bfbc97413f497069 # v4.4.1
  with:
    version: v0.38.0                          # Buildx (the client)
    driver-opts: image=moby/buildkit:v0.34.2  # BuildKit (the builder)
- uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
```

Resolve the SHA with
`gh api repos/docker/build-push-action/git/refs/tags/v7.0.0 --jq .object.sha`,
and let Dependabot/Renovate bump the SHA with the version comment. Pin
the BuildKit image by digest (`moby/buildkit:v0.34.2@sha256:...`) where
you can.

Cite: [Configure your builder — version pinning](https://docs.docker.com/build/ci/github-actions/configure-builder/#version-pinning).

**When NOT to apply.** Nothing real for CI pipelines — always pin. A
throwaway local experiment that never runs in CI can float.
