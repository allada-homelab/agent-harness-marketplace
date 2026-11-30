---
type: Best-Practice Rule
title: Authenticate private npm/pnpm/Bun registries via BuildKit secret mounts
description: Authenticate private npm/pnpm/Bun registries via `--mount=type=secret,id=npmrc,target=/root/.npmrc,required=true` (or `env=NPM_TOKEN`), never `COPY .npmrc` or `ARG NPM_TOKEN`.
tags: [secrets, auth, dependencies]
x-bp-when: node-js
---

**What.** Pass private registry tokens (`.npmrc`, `NPM_TOKEN`) via
`RUN --mount=type=secret,id=npmrc,target=/root/.npmrc,required=true` (or
`env=NPM_TOKEN,required=true` with `${NPM_TOKEN}` in a committed `.npmrc`),
never `COPY .npmrc` with literal tokens or `ARG NPM_TOKEN` (SEC-006, SEC-014).

**Why.** `ARG NPM_TOKEN` lands in `docker history` and BuildKit provenance
attestations (SEC-006, SEC-014, BUILDX-008). `COPY .npmrc` bakes the token into an
immutable layer even if a later `RUN rm /root/.npmrc` deletes it.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm,sharing=locked \
    --mount=type=bind,source=package.json,target=package.json \
    --mount=type=bind,source=package-lock.json,target=package-lock.json \
    --mount=type=secret,id=npmrc,target=/root/.npmrc,required=true \
    npm ci --omit=dev --no-audit --no-fund
```

Build with:

```bash
docker buildx build --secret id=npmrc,src="$HOME/.npmrc" -t myapp .
```

**When NOT to apply.** Projects installing only public packages from
`registry.npmjs.org`.
