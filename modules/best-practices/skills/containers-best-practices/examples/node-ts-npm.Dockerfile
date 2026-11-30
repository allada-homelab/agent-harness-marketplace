# syntax=docker/dockerfile:1
# Node.js + TypeScript production service (npm)
# Demonstrates: parallel BuildKit DAG (`build` + `deps-prod` run concurrently — DOCKER-043,
# NODE-001), bind-mounted manifests + `/root/.npm` cache mount (DOCKER-009, DOCKER-035),
# `NODE_ENV=production` in final stage ONLY (NODE-002), `COPY --link --chown` (DOCKER-040),
# `tini` + direct `node` PID 1 (never `npm start` — NODE-003), zero-dep `fetch()` HEALTHCHECK,
# and post-RUN OCI labels (DOCKER-023).
# For pnpm monorepos or Next.js standalone, see references/node-js.md (NODE-004, NODE-007).

# Shared pinned base so builder and final match Node ABI + OpenSSL/glibc (DOCKER-047, NODE-008)
FROM node:24-trixie-slim@sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4 AS base
WORKDIR /app

# ---- Stage 1A: Compile TypeScript (runs in parallel with deps-prod — DOCKER-043) ----
# Note: NODE_ENV is intentionally UNSET here so `npm ci` installs devDependencies (NODE-002).
# Default `sharing=shared` (not `locked`) lets `build` and `deps-prod` share npm's cache concurrently.
FROM base AS build
ARG TARGETARCH

RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm \
    --mount=type=bind,source=package.json,target=package.json \
    --mount=type=bind,source=package-lock.json,target=package-lock.json \
    npm ci --no-audit --no-fund

COPY package.json tsconfig.json ./
COPY src/ ./src/
RUN npm run build

# ---- Stage 1B: Production-only node_modules (runs in parallel with build — NODE-001) ----
FROM base AS deps-prod
ARG TARGETARCH

RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm \
    --mount=type=bind,source=package.json,target=package.json \
    --mount=type=bind,source=package-lock.json,target=package-lock.json \
    npm ci --omit=dev --no-audit --no-fund

# ---- Final minimal runtime stage ----
FROM base AS final

# Set NODE_ENV=production in final stage ONLY (NODE-002)
ENV NODE_ENV=production

# Install tini for proper zombie reaping if Node spawns child processes (DOCKER-006, NODE-003)
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tini \
 && rm -rf /var/lib/apt/lists/*

# Dedicated non-root numeric UID/GID (DOCKER-005)
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

# Copy ONLY prod node_modules, compiled dist/, and package.json (no src/, no tsconfig, no devDeps)
COPY --from=deps-prod --link --chown=10001:10001 /app/node_modules ./node_modules
COPY --from=build --link --chown=10001:10001 /app/dist ./dist
COPY --link --chown=10001:10001 package.json ./

USER 10001:10001
EXPOSE 3000

# Zero-dependency Node 24 native fetch() healthcheck — no curl needed (DOCKER-007, NODE-003)
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:3000/healthz').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"]

# Direct node behind tini — NEVER `npm start` as production PID 1 (NODE-003, DOCKER-048)
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["node", "dist/index.js"]

ARG IMAGE_SOURCE=""
ARG IMAGE_REVISION=""
ARG IMAGE_VERSION=""
LABEL org.opencontainers.image.source="${IMAGE_SOURCE}" \
      org.opencontainers.image.revision="${IMAGE_REVISION}" \
      org.opencontainers.image.version="${IMAGE_VERSION}"
