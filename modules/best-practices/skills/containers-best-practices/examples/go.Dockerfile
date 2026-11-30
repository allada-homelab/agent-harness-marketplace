# syntax=docker/dockerfile:1
# Go static binary service (multi-arch native cross-compile, zero QEMU)
# Demonstrates: FROM --platform=$BUILDPLATFORM cross-compilation (GOC-001, BUILDX-006),
# two-pass dual cache mounts (GOC-002, DOCKER-009, DOCKER-035),
# stripped reproducible binary (GOC-003), distroless/static:nonroot runtime (GOC-004),
# Go 1.25+ native container-aware GOMAXPROCS (GOC-005), and post-RUN OCI labels (DOCKER-023).

# ---- Builder stage: runs natively on host CPU, cross-compiles to TARGETOS/TARGETARCH ----
FROM --platform=$BUILDPLATFORM golang:1.26-trixie@sha256:f9e99477a80ccd7adfb69780510b22c7249ce9169885f18aa762cd886e75e018 AS builder
ARG TARGETOS
ARG TARGETARCH
WORKDIR /src

# Explicit cache paths matching the BuildKit mount targets below (GOC-002)
ENV GOMODCACHE=/go/pkg/mod \
    GOCACHE=/root/.cache/go-build

# Pass 1: download modules only (module cache is architecture-independent — GOC-002, DOCKER-035)
RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=bind,source=go.mod,target=go.mod \
    --mount=type=bind,source=go.sum,target=go.sum \
    go mod download

# Pass 2: compile static binary using arch-scoped build cache (GOC-001, GOC-002, GOC-003).
# Do NOT add `--network=none` here: if BuildKit prunes the gomod cache mount while Pass 1 stays
# CACHED, go build must still be able to re-fetch modules (DOCKER-009; use `--network=none` only with `-mod=vendor`).
COPY go.mod go.sum ./
COPY cmd/ ./cmd/
COPY internal/ ./internal/

RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=cache,id=gobuild-${TARGETOS:-linux}-${TARGETARCH:-amd64},target=/root/.cache/go-build,sharing=locked \
    CGO_ENABLED=0 GOOS=${TARGETOS:-linux} GOARCH=${TARGETARCH:-amd64} \
    go build -trimpath -ldflags="-s -w" -o /out/app ./cmd/app

# ---- Final minimal runtime stage (~2 MB base + binary) ----
# distroless/static ships CA certs, tzdata, and nonroot UID/GID 65532:65532 (GOC-004).
# Alternative (`FROM scratch`): explicitly copy `/etc/ssl/certs/ca-certificates.crt`,
# `/usr/share/zoneinfo` (or `import _ "time/tzdata"`), and set `USER 65532:65532`.
FROM gcr.io/distroless/static-debian13:nonroot@sha256:8ce6dd87e9823c5b48dcfb2c8604714ccb351ce59607327bcc4957448da279b5 AS final

COPY --from=builder --link --chown=65532:65532 /out/app /usr/local/bin/app

# Note (GOC-005): Do NOT hardcode ENV GOMAXPROCS — Go 1.25+ reads cgroup CPU limits dynamically.
# Set GOMEMLIMIT (~70-80% of container memory limit) at deploy time in Compose/Kubernetes.
USER 65532:65532
EXPOSE 8080

# Self-contained binary healthcheck — distroless/scratch has no curl or shell (GOC-004, DOCKER-007)
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["/usr/local/bin/app", "-healthcheck"]

ENTRYPOINT ["/usr/local/bin/app"]

ARG IMAGE_SOURCE=""
ARG IMAGE_REVISION=""
ARG IMAGE_VERSION=""
LABEL org.opencontainers.image.source="${IMAGE_SOURCE}" \
      org.opencontainers.image.revision="${IMAGE_REVISION}" \
      org.opencontainers.image.version="${IMAGE_VERSION}"
