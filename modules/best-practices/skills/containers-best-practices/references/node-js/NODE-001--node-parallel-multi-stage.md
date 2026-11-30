---
type: Best-Practice Rule
title: Parallel multi-stage Node/TS builds with `npm ci --omit=dev` and `/root/.npm` cache mounts
description: Use parallel multi-stage builds for Node/TS (`build` + `deps-prod` → `final`) with `npm ci --omit=dev` (never `npm install` or deprecated `--only=production`), bind-mounted manifests, and `/root/.npm` cache mount with default `sharing=shared`.
tags: [multi-stage, caching, dependencies]
x-bp-when: node-js
---

**What.** Split TypeScript/Node builds into parallel `build` and `deps-prod`
stages (DOCKER-043) feeding a clean `final` stage. Always use `npm ci` (never
`npm install`), `--omit=dev` for production dependencies (not deprecated
`--only=production`), bind-mounted manifests (DOCKER-035), and
`--mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm` (using the
default `sharing=shared` — npm's cache is concurrency-safe, whereas
`sharing=locked` serializes the two sibling stages!).

**Why.** `npm install` can silently mutate or ignore `package-lock.json`.
Single-stage builds ship `typescript`, `@types/*`, test runners, and raw `.ts`
source into production — bloating a ~150 MB image to 800 MB–1.5 GB. Splitting
`build` and `deps-prod` into sibling stages lets BuildKit run them concurrently
and keeps the final runtime stage free of `devDependencies`.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM node:24-trixie-slim@sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4 AS base
WORKDIR /app

FROM base AS build
ARG TARGETARCH
RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm \
    --mount=type=bind,source=package.json,target=package.json \
    --mount=type=bind,source=package-lock.json,target=package-lock.json \
    npm ci --no-audit --no-fund
COPY package.json tsconfig.json ./
COPY src/ ./src/
RUN npm run build

FROM base AS deps-prod
ARG TARGETARCH
RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm \
    --mount=type=bind,source=package.json,target=package.json \
    --mount=type=bind,source=package-lock.json,target=package-lock.json \
    npm ci --omit=dev --no-audit --no-fund

FROM base AS final
ENV NODE_ENV=production
COPY --from=deps-prod --link --chown=10001:10001 /app/node_modules ./node_modules
COPY --from=build --link --chown=10001:10001 /app/dist ./dist
COPY --link --chown=10001:10001 package.json ./
```

**When NOT to apply.** Plain JavaScript projects with zero build/transpile step
— skip the `build` stage and run only `deps-prod` → `final`.
