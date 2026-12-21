---
type: Best-Practice Rule
title: "Next.js SSR: use `output: \"standalone\"` with `HOSTNAME=\"0.0.0.0\"` and copy static + public assets"
description: "Next.js SSR: enable `output: \"standalone\"`, copy only `public/`, `.next/standalone`, and `.next/static` with `--chown` into a non-root `runner`, set `HOSTNAME=\"0.0.0.0\"` + `NEXT_TELEMETRY_DISABLED=1`, and run `node server.js`."
tags: [image-size, network]
x-bp-when: node-js
generated: {by: "process:rules-sweep", at: "2026-12-21T14:56:26.063579Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:54:15.007895Z", x-bp-against: "nextjs@bd02ac6 (docs read; Next.js build observed in sweep, not re-run); Docker Engine 29.9.0 (HOSTNAME check), Buildx v0.38.0, Compose v5.6.0"}
  - {by: "process:rules-sweep", at: "2026-12-21T14:56:26.063579Z", x-bp-against: "distroless@6e0856fa6150; nginx-unprivileged@2c14cd91735f; Docker Engine 29.9.0"}
---

**What.** Enable `output: "standalone"` in `next.config.ts` so Next.js traces
only the minimal runtime subset of `node_modules`. Copy `/app/public`,
`/app/.next/standalone`, and `/app/.next/static` with `--chown=10001:10001`
into a minimal non-root `runner` stage, set `ENV HOSTNAME="0.0.0.0" PORT=3000 NODE_ENV=production NEXT_TELEMETRY_DISABLED=1`,
and run `CMD ["node", "server.js"]`.

**Why.** Without `output: "standalone"`, Next.js images ship the entire
`node_modules` tree (500 MB–1 GB+). Standalone `server.js` binds
`process.env.HOSTNAME || '0.0.0.0'` (observed in the sweep, Next.js 16.5.3), and
Docker sets `HOSTNAME` to the container ID, so without the override it binds
the address that name resolves to, not all interfaces. Observed on Docker Engine
29.9.0: `$HOSTNAME` in a container is the short container ID and resolves to a
non-loopback address, so a loopback `HEALTHCHECK` would fail (the bind itself
was not run live).

Source: https://github.com/vercel/next.js/blob/bd02ac6828eae4869bfb14425901515afc2173e9/docs/01-app/03-api-reference/05-config/01-next-config-js/output.mdx#L45-L69

> If your project needs to listen to a specific port or hostname, you can define `PORT` or `HOSTNAME` environment variables before running `server.js`.

`next build` also copies the `.env` and `.env.production` it loaded into
`.next/standalone`, and the `COPY` below ships that directory wholesale, so a
secret in either file lands in the image (SEC-012 misses it: there is no
`COPY .env`). Keep `.env*` out of the build context with `.dockerignore` (SEC-015), or
`rm -f .next/standalone/.env .next/standalone/.env.production` in the builder
after the build, keep only non-secret defaults in them, and pass secrets as
runtime environment variables. Observed in the sweep (Next.js 16.5.3):
`ls -a .next/standalone` listed both files and `cat` printed the secret.

Source: https://github.com/vercel/next.js/blob/bd02ac6828eae4869bfb14425901515afc2173e9/docs/01-app/03-api-reference/05-config/01-next-config-js/output.mdx#L84-L94

> When `next build` loads a `.env` or `.env.production` file, standalone output includes a copy of it in `.next/standalone`.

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

In a monorepo the standalone tree nests the app: with an npm workspace and a root
lockfile the server was `.next/standalone/packages/web/server.js`, with or without
`outputFileTracingRoot` (observed in the sweep). Then `WORKDIR`, `CMD ["node",
"server.js"]` and the `public` and `.next/static` copy targets must use that
nested path. Set `outputFileTracingRoot` only when the inferred root is wrong.

Source: https://github.com/vercel/next.js/blob/bd02ac6828eae4869bfb14425901515afc2173e9/docs/01-app/03-api-reference/05-config/01-next-config-js/output.mdx#L96-L104

> To include files outside of this folder you can set `outputFileTracingRoot` in your `next.config.js`.

**When NOT to apply.** Static Next.js exports (`output: "export"`) — serve
those via `nginx/nginx-unprivileged` (NODE-006) with no Node runtime at all.
