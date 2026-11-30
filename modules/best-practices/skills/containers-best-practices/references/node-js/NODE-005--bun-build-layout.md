---
type: Best-Practice Rule
title: "Bun in Docker: bundle without dead `node_modules` (or `--packages=external` + `deps-prod`), `bun.lock` + cache mounts, and libc parity for `--compile`"
description: "Bun in Docker: use `oven/bun:<ver>-slim` (or `-distroless`), `--mount=type=cache,target=/root/.bun/install/cache` (`--frozen-lockfile`, text `bun.lock`), bundled `bun build --target bun` without dead `node_modules` (or `--packages=external` + `deps-prod`), and glibc-matching `distroless/base-debian13:nonroot` for Debian-compiled `bun build --compile` binaries (`bun-linux-x64-musl`/`bun-linux-arm64-musl` for Alpine)."
tags: [packaging, lockfile, caching]
x-bp-when: node-js
---

**What.** Use pinned `oven/bun:<ver>-slim` (or `oven/bun:<ver>-distroless` for
hardened runtimes), mount
`--mount=type=cache,id=bun-${TARGETARCH:-amd64},target=/root/.bun/install/cache`
immediately after `RUN` (never after `cd ... &&`; keep default `sharing=shared`
when sibling stages share the cache), pass `--frozen-lockfile` against Bun
1.2+'s text `bun.lock`, and run `bun dist/index.js` directly as non-root
`USER 1000:1000` (`bun`). Because `bun build --target bun` inlines JS
dependencies by default, do **not** also copy `node_modules` into `final`
(unless you explicitly pass `--packages=external` for native addons, in which
case pair it with a sibling `deps-prod` stage). When using `bun build --compile`,
pair Debian-compiled binaries with `gcr.io/distroless/base-debian13:nonroot`
(glibc), never Alpine or `scratch` unless compiled with
`--target=bun-linux-x64-musl` or `--target=bun-linux-arm64-musl`.

**Why.** Four frequent Bun Docker failures:
1. Placing `--mount=type=cache` after `cd /temp &&` is a Dockerfile syntax error — use `WORKDIR` instead of `cd` (DOCKER-012).
2. `bun build` already bundles dependencies into `dist/index.js`, so shipping a separate `deps-prod` `node_modules` tree beside a default bundle wastes space and CVE surface; conversely, running `bun test` inside the Dockerfile fails with exit 1 when no test files are copied under `src/`.
3. `bun build --compile` on Debian dynamically links glibc; dropping that binary into `alpine` or `scratch` crashes immediately with `not found`.
4. Mounting `/root/.bun/install/cache` after switching to `USER bun` (`1000:1000`) fails with `EACCES` unless `uid=1000,gid=1000` and `BUN_INSTALL_CACHE_DIR` match (DOCKER-009).

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM oven/bun:1-slim@sha256:b780593f3e10918cbdaec3d5a08d52224b9198069a65eb47812085c2ec007643 AS base
WORKDIR /app

FROM base AS build
ARG TARGETARCH
RUN --mount=type=cache,id=bun-${TARGETARCH:-amd64},target=/root/.bun/install/cache \
    --mount=type=bind,source=package.json,target=package.json \
    --mount=type=bind,source=bun.lock,target=bun.lock \
    bun install --frozen-lockfile
COPY package.json tsconfig.json ./
COPY src/ ./src/
RUN bun build ./src/index.ts --outdir ./dist --target bun --minify

FROM base AS final
ENV NODE_ENV=production
COPY --from=build --link --chown=1000:1000 /app/dist ./dist
COPY --link --chown=1000:1000 package.json ./
USER 1000:1000
ENTRYPOINT ["bun", "dist/index.js"]
```

**When NOT to apply.** Projects running on Node.js (NODE-001, NODE-004).
