---
type: Best-Practice Rule
title: "Next.js SSR: use `output: \"standalone\"` with `HOSTNAME=\"0.0.0.0\"` and copy static + public assets"
description: "Next.js SSR: enable `output: \"standalone\"`, copy only `public/`, `.next/standalone`, and `.next/static` with `--chown` into a non-root `runner`, set `HOSTNAME=\"0.0.0.0\"` + `NEXT_TELEMETRY_DISABLED=1`, and run `node server.js`."
tags: [image-size, network]
x-bp-when: node-js
---

**What.** Enable `output: "standalone"` in `next.config.ts` so Next.js traces
only the minimal runtime subset of `node_modules`. Copy `/app/public`,
`/app/.next/standalone`, and `/app/.next/static` with `--chown=10001:10001`
into a minimal non-root `runner` stage, set `ENV HOSTNAME="0.0.0.0" PORT=3000 NODE_ENV=production NEXT_TELEMETRY_DISABLED=1`,
and run `CMD ["node", "server.js"]`.

**Why.** Without `output: "standalone"`, Next.js images ship the entire
`node_modules` tree (500 MB–1 GB+). Without `HOSTNAME="0.0.0.0"`, `server.js`
binds `127.0.0.1` inside the container and refuses all external traffic.
Forgetting `.next/static` or `public/` makes pages render while every CSS, JS,
and image asset returns 404.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM node:24-trixie-slim@sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4 AS base
WORKDIR /app

FROM base AS deps
ARG TARGETARCH
RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm,sharing=locked \
    --mount=type=bind,source=package.json,target=package.json \
    --mount=type=bind,source=package-lock.json,target=package-lock.json \
    npm ci --no-audit --no-fund

FROM base AS builder
ENV NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY package.json next.config.ts tsconfig.json ./
COPY public/ ./public/
COPY src/ ./src/
RUN --mount=type=cache,id=next-cache,target=/app/.next/cache \
    npm run build

FROM base AS runner
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=3000 \
    HOSTNAME="0.0.0.0"
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=builder --link --chown=10001:10001 /app/public ./public
COPY --from=builder --link --chown=10001:10001 /app/.next/standalone ./
COPY --from=builder --link --chown=10001:10001 /app/.next/static ./.next/static
USER 10001:10001
EXPOSE 3000
CMD ["node", "server.js"]
```

**When NOT to apply.** Static Next.js exports (`output: "export"`) — serve
those via `nginxinc/nginx-unprivileged` (NODE-006) with no Node runtime at all.
