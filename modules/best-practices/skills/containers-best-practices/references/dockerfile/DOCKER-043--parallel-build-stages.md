---
type: Best-Practice Rule
title: Structure independent build stages as a parallel BuildKit DAG with narrow subtree copies
description: Structure independent build stages (frontend, backend, prod-deps) as a parallel BuildKit DAG with narrow subtree copies so stages run concurrently without cross-invalidating caches.
tags: [build-performance, multi-stage]
x-bp-when: dockerfile
---

**What.** In multi-stage builds with independent workstreams (e.g., frontend +
backend in a polyglot repo, or `build` + `deps-prod` in Node/Bun), declare them
as sibling `FROM` stages with no dependency edge between them and copy only
each stage's own subtree (`COPY frontend/ ./`, `COPY backend/ ./`).

**Why.** BuildKit builds independent stages **concurrently** and skips any
stage unreachable from the target. Linearizing frontend and backend into one
stage (or running broad `COPY . .` in both stages) serializes the build and
causes backend edits to invalidate the frontend build cache (and vice versa).

**How.**

```dockerfile
# syntax=docker/dockerfile:1
# Runs concurrently with backend-builder; only frontend/ edits invalidate it
FROM node:24-trixie-slim@sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4 AS frontend-builder
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,id=npm,target=/root/.npm,sharing=locked npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Runs concurrently with frontend-builder; only backend/ edits invalidate it
FROM --platform=$BUILDPLATFORM golang:1.26-trixie@sha256:f9e99477a80ccd7adfb69780510b22c7249ce9169885f18aa762cd886e75e018 AS backend-builder
WORKDIR /src
COPY backend/ ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/app ./cmd/app

# Final stage assembles both outputs
FROM gcr.io/distroless/static-debian13:nonroot@sha256:8ce6dd87e9823c5b48dcfb2c8604714ccb351ce59607327bcc4957448da279b5 AS final
COPY --from=backend-builder --link --chown=65532:65532 /out/app /usr/local/bin/app
COPY --from=frontend-builder --link --chown=65532:65532 /web/dist /app/static
```

**When NOT to apply.** Single-component builds with one linear dependency chain.
