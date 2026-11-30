# syntax=docker/dockerfile:1
# Bun + TypeScript production service
# Demonstrates: parallel BuildKit DAG (`deps-prod` + `build` — DOCKER-043, NODE-005),
# BuildKit cache mount at `/root/.bun/install/cache`, Bun 1.2+ text `bun.lock` with
# `--frozen-lockfile`, non-root `bun` user (`1000:1000`), direct `bun dist/index.js`
# (no `bun run start` wrapper), zero-dep `fetch()` HEALTHCHECK, and post-RUN OCI labels.
#
# Hardened alternatives (NODE-005):
#   - Replace final `FROM base` with `oven/bun:1-distroless@sha256:3a210956422ad81cf7532e1fc1f2eb9275d6ef4c2337a9d25d530f798e80726a`
#     for a zero-shell runtime.
#   - Or compile a standalone binary (`bun build ./src/index.ts --compile --minify --outfile /out/app`)
#     and copy it into `gcr.io/distroless/base-debian13:nonroot@sha256:7088bf1cdc94a65af4e0d5ad94518ed489a372dec1ece38ff4411c6c15fb5864`
#     (glibc — do NOT copy a Debian-compiled Bun binary into Alpine or scratch).

FROM oven/bun:1-slim@sha256:b780593f3e10918cbdaec3d5a08d52224b9198069a65eb47812085c2ec007643 AS base
WORKDIR /app

# ---- Stage 1A: Production dependencies (parallel with build — DOCKER-043, NODE-005) ----
FROM base AS deps-prod
ARG TARGETARCH

# `--mount` must immediately follow RUN before any shell commands (NODE-005)
RUN --mount=type=cache,id=bun-${TARGETARCH:-amd64},target=/root/.bun/install/cache,sharing=locked \
    --mount=type=bind,source=package.json,target=package.json \
    --mount=type=bind,source=bun.lock,target=bun.lock \
    bun install --frozen-lockfile --production

# ---- Stage 1B: Dev deps + test + bundle (parallel with deps-prod) ----
FROM base AS build
ARG TARGETARCH

RUN --mount=type=cache,id=bun-${TARGETARCH:-amd64},target=/root/.bun/install/cache,sharing=locked \
    --mount=type=bind,source=package.json,target=package.json \
    --mount=type=bind,source=bun.lock,target=bun.lock \
    bun install --frozen-lockfile

COPY package.json tsconfig.json ./
COPY src/ ./src/
RUN bun test \
 && bun build ./src/index.ts --outdir ./dist --target bun

# ---- Final minimal runtime stage ----
FROM base AS final
ENV NODE_ENV=production

# Built-in `bun` user is UID/GID 1000:1000 in oven/bun images (DOCKER-005, DOCKER-040)
COPY --from=deps-prod --link --chown=1000:1000 /app/node_modules ./node_modules
COPY --from=build --link --chown=1000:1000 /app/dist ./dist
COPY --link --chown=1000:1000 package.json ./

USER 1000:1000
EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["bun", "-e", "fetch('http://127.0.0.1:3000/healthz').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"]

# Direct exec-form bun entrypoint — avoid `bun run start` script wrapper (NODE-003, NODE-005)
ENTRYPOINT ["bun", "dist/index.js"]

ARG IMAGE_SOURCE=""
ARG IMAGE_REVISION=""
ARG IMAGE_VERSION=""
LABEL org.opencontainers.image.source="${IMAGE_SOURCE}" \
      org.opencontainers.image.revision="${IMAGE_REVISION}" \
      org.opencontainers.image.version="${IMAGE_VERSION}"
