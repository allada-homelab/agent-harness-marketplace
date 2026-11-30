# syntax=docker/dockerfile:1
# React / Vite static SPA served by nginxinc/nginx-unprivileged
# Demonstrates: Node builder → unprivileged Nginx runtime (~20 MB, UID 101, port 8080 — NODE-006),
# public `VITE_*` ARG placed AFTER `npm ci` (never secrets!), SPA `try_files`, immutable asset
# caching + no-cache `index.html`, local `/__healthz` (COMPOSE-014), read-only rootfs `/tmp`
# temp paths (DOCKER-045, SEC-031), `STOPSIGNAL SIGQUIT` (DOCKER-046), and post-RUN OCI labels.

# ---- Builder stage: install & bundle static assets ----
FROM node:24-trixie-slim@sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4 AS builder
ARG TARGETARCH
WORKDIR /app

RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm,sharing=locked \
    --mount=type=bind,source=package.json,target=package.json \
    --mount=type=bind,source=package-lock.json,target=package-lock.json \
    npm ci --no-audit --no-fund

COPY package.json tsconfig.json vite.config.ts index.html ./
COPY public/ ./public/
COPY src/ ./src/

# Declare public build-time config AFTER `npm ci` so changing it never busts dependencies.
# WARNING (NODE-006, SEC-006): NEVER pass secrets in VITE_* — they ship in browser JS & provenance!
ARG VITE_API_URL=""
ENV VITE_API_URL="${VITE_API_URL}"
RUN npm run build

# ---- Final minimal runtime stage: unprivileged Nginx (UID 101:101, port 8080) ----
FROM nginxinc/nginx-unprivileged:1.29-alpine@sha256:0c79d56aee561a1d81c63f00eee5fb5fe29279560cdc55e91425133104c7fbe6 AS final

# Inline SPA server config (DOCKER-014, DOCKER-045, COMPOSE-014, NODE-006)
# The base image's `/etc/nginx/nginx.conf` already places pid and temp paths under `/tmp`,
# so `--read-only --tmpfs /tmp` works out of the box without duplicating temp directives here.
COPY --chown=101:101 <<'EOF' /etc/nginx/conf.d/default.conf
server {
    listen 8080;
    server_name _;

    root /usr/share/nginx/html;
    index index.html;

    # Local liveness endpoint — never proxies upstream (COMPOSE-014)
    location = /__healthz {
        access_log off;
        default_type text/plain;
        return 200 "ok\n";
    }

    # Content-hashed Vite assets: cache aggressively forever
    location /assets/ {
        add_header Cache-Control "public, max-age=31536000, immutable";
        try_files $uri =404;
    }

    # Never cache index.html aggressively (otherwise browsers reference deleted chunk hashes)
    location = /index.html {
        add_header Cache-Control "no-cache";
    }

    # SPA client-side routing fallback
    location / {
        try_files $uri $uri/ /index.html;
    }
}
EOF

# Copy ONLY built static files (no Node, no npm, no source — NODE-006, DOCKER-040)
COPY --from=builder --link --chown=101:101 /app/dist /usr/share/nginx/html

USER 101:101
EXPOSE 8080

# Base image already sets StopSignal=SIGQUIT for graceful worker drain (verify with `docker image inspect` — DOCKER-046)

# BusyBox wget is already present in alpine; no curl install needed (DOCKER-007, COMPOSE-014)
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/__healthz"]

ARG IMAGE_SOURCE=""
ARG IMAGE_REVISION=""
ARG IMAGE_VERSION=""
LABEL org.opencontainers.image.source="${IMAGE_SOURCE}" \
      org.opencontainers.image.revision="${IMAGE_REVISION}" \
      org.opencontainers.image.version="${IMAGE_VERSION}"
