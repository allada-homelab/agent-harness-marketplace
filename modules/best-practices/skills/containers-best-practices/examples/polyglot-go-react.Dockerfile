# syntax=docker/dockerfile:1
# Polyglot full-stack service: React/Vite frontend + Go backend in one ~15 MB distroless image
# Demonstrates: parallel BuildKit DAG (frontend-builder & backend-builder execute concurrently
# with narrow subtree copies — DOCKER-043), native Go cross-compilation with zero QEMU
# (GOC-001, GOC-002), zero Node/Go toolchains in final image, `distroless/static:nonroot`
# serving static assets (or embed via `go:embed` if preferred), and post-RUN OCI labels.
#
# Expected repo layout:
#   frontend/  (package.json, package-lock.json, vite.config.ts, src/, ...)
#   backend/   (go.mod, go.sum, cmd/, internal/, ...)

# ---- Branch A: Frontend builder (runs concurrently with backend-builder — DOCKER-043) ----
FROM --platform=$BUILDPLATFORM node:24-trixie-slim@sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4 AS frontend-builder
ARG BUILDARCH
WORKDIR /web

# Static JS/CSS output is architecture-independent, so building on BUILDPLATFORM avoids QEMU!
RUN --mount=type=cache,id=npm-${BUILDARCH:-amd64},target=/root/.npm,sharing=locked \
    --mount=type=bind,source=frontend/package.json,target=package.json \
    --mount=type=bind,source=frontend/package-lock.json,target=package-lock.json \
    npm ci --no-audit --no-fund

COPY frontend/package.json frontend/tsconfig.json frontend/vite.config.ts frontend/index.html ./
COPY frontend/public/ ./public/
COPY frontend/src/ ./src/
RUN npm run build

# ---- Branch B: Go backend builder (runs concurrently; native cross-compile — GOC-001, GOC-002) ----
FROM --platform=$BUILDPLATFORM golang:1.26-trixie@sha256:f9e99477a80ccd7adfb69780510b22c7249ce9169885f18aa762cd886e75e018 AS backend-builder
ARG TARGETOS
ARG TARGETARCH
WORKDIR /src

ENV GOMODCACHE=/go/pkg/mod \
    GOCACHE=/root/.cache/go-build

RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=bind,source=backend/go.mod,target=go.mod \
    --mount=type=bind,source=backend/go.sum,target=go.sum \
    go mod download

COPY backend/go.mod backend/go.sum ./
COPY backend/cmd/ ./cmd/
COPY backend/internal/ ./internal/

RUN --mount=type=cache,id=gomod,target=/go/pkg/mod,sharing=locked \
    --mount=type=cache,id=gobuild-${TARGETOS:-linux}-${TARGETARCH:-amd64},target=/root/.cache/go-build,sharing=locked \
    --network=none \
    CGO_ENABLED=0 GOOS=${TARGETOS:-linux} GOARCH=${TARGETARCH:-amd64} \
    go build -trimpath -ldflags="-s -w" -o /out/app ./cmd/app

# ---- Final minimal runtime stage (~2 MB distroless base + Go binary + static assets) ----
FROM gcr.io/distroless/static-debian13:nonroot@sha256:8ce6dd87e9823c5b48dcfb2c8604714ccb351ce59607327bcc4957448da279b5 AS final

COPY --from=backend-builder --link --chown=65532:65532 /out/app /usr/local/bin/app
COPY --from=frontend-builder --link --chown=65532:65532 /web/dist /app/static

ENV STATIC_DIR="/app/static"
USER 65532:65532
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["/usr/local/bin/app", "-healthcheck"]

ENTRYPOINT ["/usr/local/bin/app"]

ARG IMAGE_SOURCE=""
ARG IMAGE_REVISION=""
ARG IMAGE_VERSION=""
LABEL org.opencontainers.image.source="${IMAGE_SOURCE}" \
      org.opencontainers.image.revision="${IMAGE_REVISION}" \
      org.opencontainers.image.version="${IMAGE_VERSION}"
