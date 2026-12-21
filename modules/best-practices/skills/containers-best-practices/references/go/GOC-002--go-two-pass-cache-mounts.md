---
type: Best-Practice Rule
title: Two-pass Go build with dual BuildKit cache mounts
description: "Two-pass Go build with dual BuildKit cache mounts: bind-mount `go.mod`/`go.sum` for `go mod download` (`/go/pkg/mod`, arch-independent), then compile with `/root/.cache/go-build` scoped by `${TARGETOS}-${TARGETARCH}` (omit `--network=none` unless modules are vendored or in a layer, DOCKER-009)."
tags: [caching, build-performance]
x-bp-when: go
generated: {by: "process:defect-fix", at: "2026-12-21T04:34:05.238119Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:34:05.238119Z", x-bp-against: "docker build --platform linux/arm64 on Engine 29.9.0: orig yields x86-64, fixed yields aarch64"}
sources:
  - {id: "buildkit-multi-platform-args", resource: "https://docs.docker.com/build/building/multi-platform/"}
---

**What.** Split dependency fetching from compilation and mount both Go caches:
1. **Pass 1:** Bind-mount `go.mod` and `go.sum` (DOCKER-035) and run `go mod download` with `--mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked`.
2. **Pass 2:** Copy source and run `go build` with both `/go/pkg/mod` (arch-independent) and `/root/.cache/go-build` scoped by `${TARGETOS}-${TARGETARCH}` (DOCKER-017). Do **not** add `--network=none` to Pass 2 when modules live only in the cache mount: if BuildKit prunes the `gomod` cache mount while Pass 1 stays `CACHED`, Pass 2 must still be able to re-fetch modules (DOCKER-009). Use `--network=none` only with `-mod=vendor` or modules baked into a layer.

Declare `ENV GOMODCACHE=/go/pkg/mod GOCACHE=/root/.cache/go-build` explicitly so
the cache mount targets match even if `GOPATH` or `HOME` changes. See
[GO-015](../../../go-best-practices/references/tooling/GO-015--go-mod-sum-commits.md) for `go.mod` /
`go.sum` pin hygiene.

**Why.** Without the two-pass split, every source edit re-fetches modules.
Without the `/root/.cache/go-build` cache mount, every source edit recompiles
the entire dependency graph from scratch. Without scoping `gobuild`'s cache
`id=` by `${TARGETOS}-${TARGETARCH}`, concurrent or alternating multi-arch
builds thrash the shared build cache.

**How.**

```dockerfile
# Declare in this stage (DOCKER-036, GOC-001); without them the ${...:-default}s below always build linux/amd64
ARG TARGETOS
ARG TARGETARCH
ENV GOMODCACHE=/go/pkg/mod \
    GOCACHE=/root/.cache/go-build

# Pass 1: modules only (arch-independent)
RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=bind,source=go.mod,target=go.mod \
    --mount=type=bind,source=go.sum,target=go.sum \
    go mod download

# Pass 2: compile using both caches (no --network=none while modules live only in cache mount — DOCKER-009)
COPY go.mod go.sum ./
COPY cmd/ ./cmd/
COPY internal/ ./internal/
RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=cache,id=gobuild-${TARGETOS:-linux}-${TARGETARCH:-amd64},target=/root/.cache/go-build,sharing=locked \
    CGO_ENABLED=0 GOOS=${TARGETOS:-linux} GOARCH=${TARGETARCH:-amd64} \
    go build -trimpath -ldflags="-s -w" -o /out/app ./cmd/app
```

**When NOT to apply.** Vendored repositories (`vendor/` committed) where
`go mod download` is unnecessary — pass `-mod=vendor` directly with
`--network=none` and keep the `gobuild` cache mount.
