---
type: Best-Practice Rule
title: Cross-compile Go natively via `FROM --platform=$BUILDPLATFORM`
description: Cross-compile Go natively via `FROM --platform=$BUILDPLATFORM golang:...` + `ARG TARGETOS TARGETARCH` + `CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH` (never QEMU emulation).
tags: [multi-platform, build-performance]
x-bp-when: go
---

**What.** Run the Go compiler stage on the builder host's native architecture
(`FROM --platform=$BUILDPLATFORM golang:... AS builder`), redeclare
`ARG TARGETOS` and `ARG TARGETARCH` inside the stage (DOCKER-036), and compile
with `CGO_ENABLED=0 GOOS=$TARGETOS GOARCH=$TARGETARCH`. Never let multi-arch
Go builds fall back to QEMU emulation.

**Why.** Running `go build` under QEMU user-mode emulation for non-native
architectures (e.g., building `linux/arm64` on an `amd64` CI runner) is 10–30×
slower and occasionally triggers QEMU goroutine/signal bugs. Go's toolchain
cross-compiles pure Go binaries natively in milliseconds. Meanwhile, forgetting
`CGO_ENABLED=0` produces a dynamically linked glibc binary that crashes inside
`distroless/static` or `scratch` with the cryptic error
`exec /usr/local/bin/app: no such file or directory`.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM --platform=$BUILDPLATFORM golang:1.26-trixie@sha256:f9e99477a80ccd7adfb69780510b22c7249ce9169885f18aa762cd886e75e018 AS builder
ARG TARGETOS
ARG TARGETARCH
WORKDIR /src

RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=bind,source=go.mod,target=go.mod \
    --mount=type=bind,source=go.sum,target=go.sum \
    go mod download

COPY go.mod go.sum ./
COPY cmd/ ./cmd/
COPY internal/ ./internal/

RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=cache,id=gobuild-${TARGETOS:-linux}-${TARGETARCH:-amd64},target=/root/.cache/go-build,sharing=locked \
    CGO_ENABLED=0 GOOS=${TARGETOS:-linux} GOARCH=${TARGETARCH:-amd64} \
    go build -trimpath -ldflags="-s -w" -o /out/app ./cmd/app
```

**When NOT to apply.** Projects that genuinely require CGO (e.g., C SQLite
bindings or C system libraries — prefer pure-Go drivers like `modernc.org/sqlite`
when possible). When CGO is unavoidable, either use native per-architecture
runners (BUILDX-006) or a cross-C toolchain (`zig cc` / Debian cross-compilers)
and switch the runtime stage from `distroless/static` to `distroless/cc` or
`debian:trixie-slim`.
