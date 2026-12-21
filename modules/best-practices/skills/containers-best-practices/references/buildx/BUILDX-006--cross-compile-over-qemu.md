---
type: Best-Practice Rule
title: Cross-compile or build natively instead of QEMU emulation for multi-arch
description: "Avoid QEMU emulation for non-trivial multi-arch builds. For compiled languages, cross-compile first: put the build stage on `FROM --platform=$BUILDPLATFORM` and pass `TARGETOS`/`TARGETARCH` to the compiler. Use native nodes per architecture (a multi-node builder, or separate CI jobs + `imagetools create`) for builds that can't cross-compile."
tags: [multi-platform, build-performance]
x-bp-when: multi-platform
generated: {by: "process:rules-sweep", at: "2026-12-21T14:56:26.219665Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:56:26.219665Z", x-bp-against: "distroless@6e0856fa6150; nginx-unprivileged@2c14cd91735f; Docker Engine 29.9.0"}
---

**What.** `docker buildx build --platform linux/amd64,linux/arm64`
under a single-node builder uses QEMU to emulate the non-native
architecture. This is *slow* for CPU-heavy builds — often many times
slower than native. Docker names three strategies: QEMU, a builder
with multiple native nodes, and cross-compilation with multi-stage
builds. For compiled languages with cross-compilers (Go, Rust, C),
cross-compile first: pin the build stage to the builder's own platform
with `FROM --platform=$BUILDPLATFORM` and pass `TARGETOS` /
`TARGETARCH` to the compiler. Only the final stage's `RUN` steps (if
any) then run under QEMU, and no extra runners are needed. For builds
that cannot cross-compile (native extensions, `apt-get install` of
compiled dependencies), set up a multi-node builder with one native
node per architecture, or use per-arch CI runners that combine into a
manifest list.

**Why.** QEMU emulation tax is real:

- Compilation (gcc, rustc, golang) grinds under emulation.
- Native dependency builds (npm `node-gyp`, Python C extensions, Rust crates) are slowest and sometimes hit bugs unique to emulation.
- Time savings disappear after multiple cache misses.

For small images (single `apt-get install` + scripts), QEMU is fine —
the build is I/O bound, not CPU bound.

**How.** Option 1 — cross-compile in a build stage that runs on the
builder's native platform:

```dockerfile
# syntax=docker/dockerfile:1
FROM --platform=$BUILDPLATFORM golang:1.25-alpine AS build
ARG TARGETOS TARGETARCH
WORKDIR /src
COPY . .
RUN CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH go build -o /out/server .

FROM gcr.io/distroless/static-debian13
COPY --from=build /out/server /server
ENTRYPOINT ["/server"]
```

`TARGETOS` and `TARGETARCH` are predefined in the global scope but not
inherited by stages, so the `ARG` line is required. Checked live (Buildx
v0.38.0): a `FROM --platform=$BUILDPLATFORM` stage built for
`linux/arm64` on an x86_64 host ran as `x86_64` with
`TARGETARCH=arm64`.

Option 2 — multi-node buildx builder (one builder, multiple
backends):

```bash
# Native amd64 (local)
docker buildx create --name multi --driver docker-container --platform linux/amd64 --node local
# Native arm64 (remote SSH)
docker buildx create --append --name multi --platform linux/arm64 \
  --node remote-arm64 ssh://user@arm64-host
docker buildx use multi

docker buildx build --platform linux/amd64,linux/arm64 --push -t myimage .
# amd64 stage runs on local node, arm64 stage runs on remote, in parallel
```

Option 3 — separate CI jobs per arch, then merge into a manifest list:

```yaml
# .github/workflows/build.yml — sketched
jobs:
  build-amd64:
    runs-on: ubuntu-latest
    steps:
      - uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
        with:
          platforms: linux/amd64
          tags: ghcr.io/myorg/api:${{ github.sha }}-amd64
          push: true

  build-arm64:
    runs-on: ubuntu-24.04-arm   # native ARM runner
    steps:
      - uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
        with:
          platforms: linux/arm64
          tags: ghcr.io/myorg/api:${{ github.sha }}-arm64
          push: true

  manifest:
    needs: [build-amd64, build-arm64]
    runs-on: ubuntu-latest
    steps:
      - run: |
          docker buildx imagetools create \
            --tag ghcr.io/myorg/api:${{ github.sha }} \
            ghcr.io/myorg/api:${{ github.sha }}-amd64 \
            ghcr.io/myorg/api:${{ github.sha }}-arm64
```

GitHub now offers free `ubuntu-*-arm` native ARM runners for public
repos; AWS Graviton, Oracle Ampere, and similar cover production-scale
needs.

Cite: [Multi-platform builds — strategies](https://docs.docker.com/build/building/multi-platform/#strategies),
[cross-compilation](https://docs.docker.com/build/building/multi-platform/#cross-compilation),
[Dockerfile `FROM --platform`](https://docs.docker.com/reference/dockerfile/#from),
[multi-platform build arguments](https://docs.docker.com/build/building/variables/#multi-platform-build-arguments),
[buildx imagetools create](https://docs.docker.com/reference/cli/docker/buildx/imagetools/create/).

**When NOT to apply.** Builds where QEMU overhead is small (tiny
images, I/O-bound steps). Hobby projects where the CI complexity isn't
worth the speedup. Single-arch deployments — don't pay multi-arch tax
at all (SEC-004).
