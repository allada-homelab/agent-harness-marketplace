---
type: Best-Practice Rule
title: Serve React/Vite static SPAs from `nginxinc/nginx-unprivileged`, never a Node container
description: Serve React/Vite static SPAs from `nginxinc/nginx-unprivileged` (UID 101, port 8080, inherits `SIGQUIT` and `/tmp` paths for `--read-only`, SPA `try_files`, `/assets/` `immutable` + `index.html` `no-cache`, `/__healthz`), never a Node runtime; never put secrets in `VITE_*`/`NEXT_PUBLIC_*` build `ARG`s.
tags: [least-privilege, image-size]
x-bp-when: node-js
---

**What.** Build static frontends (React/Vite, static Astro/SvelteKit) in a
Node or Bun `builder` stage, then copy only `dist/` into
`nginxinc/nginx-unprivileged:<ver>-alpine` (UID `101:101`, port `8080`).
Configure SPA `try_files $uri $uri/ /index.html;`, `Cache-Control: immutable`
on hashed `/assets/` only (`no-cache` on `index.html`), a local
`location = /__healthz` (COMPOSE-014), `/tmp` temp paths for `--read-only`
(DOCKER-045), and `STOPSIGNAL SIGQUIT` (DOCKER-046). Declare public `ARG VITE_*`
variables *after* `npm ci` and never pass secrets in `VITE_*` / `NEXT_PUBLIC_*`.

**Why.** Serving static assets via `vite preview`, `npx serve`, or a Node
runtime ships a 200–400 MB JS runtime with unnecessary CVE exposure. Using
stock `nginx` runs root on port 80 (DOCKER-005). Caching `index.html` as
`immutable` serves stale HTML pointing at deleted JS chunk hashes after deploy.
Declaring `ARG VITE_*` before `npm ci` busts the entire dependency cache on
every config tweak, and any secret in `VITE_*` is baked into public browser JS
and image provenance (SEC-006, SEC-014, BUILDX-008).

**How.** See [`examples/react-spa-nginx.Dockerfile`](../../examples/react-spa-nginx.Dockerfile)
for the complete Dockerfile and inline Nginx config. Caddy is a clean
alternative when automatic compression and simpler `Caddyfile` syntax are
preferred.

**When NOT to apply.** Server-side rendered (SSR) apps that execute JS per
request — use NODE-007 (Next.js standalone) or NODE-001.
