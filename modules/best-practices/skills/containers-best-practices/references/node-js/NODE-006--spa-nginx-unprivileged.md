---
type: Best-Practice Rule
title: Serve React/Vite static SPAs from `nginx/nginx-unprivileged`, never a Node container
description: Serve React/Vite static SPAs from `nginx/nginx-unprivileged` (UID 101, port 8080, inherits `SIGQUIT` and `/tmp` paths for `--read-only`, SPA `try_files`, `/assets/` `immutable` + `index.html` `no-cache`, `/__healthz`), never a Node runtime; never put secrets in `VITE_*`/`NEXT_PUBLIC_*` build `ARG`s.
tags: [least-privilege, image-size]
x-bp-when: node-js
generated: {by: "process:rules-sweep", at: "2026-12-21T14:53:59.375941Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:53:59.375941Z", x-bp-against: "nginx-unprivileged@2c14cd91735f; Docker Engine 29.9.0"}
---

**What.** Build static frontends (React/Vite, static Astro/SvelteKit) in a
Node or Bun `builder` stage, then copy only `dist/` into
`nginx/nginx-unprivileged:<ver>-alpine` (UID `101:101`, port `8080`).
The old `nginxinc/nginx-unprivileged` repository hosts only releases before
1.31.7 (mainline) / 1.30.6 (stable), so a `FROM` on it is frozen:

Source: https://github.com/nginx/docker-nginx-unprivileged/blob/2c14cd91735f/README.md#L21-L30

> **Note**: For releases prior to NGINX 1.31.7 (mainline branch) and 1.30.6 (stable branch), use the old registry link <https://hub.docker.com/r/nginxinc/nginx-unprivileged>

Observed on Docker Engine 29.9.0: `nginx/nginx-unprivileged:stable-alpine` was
NGINX 1.30.9 (created 2026-12-21), `nginxinc/nginx-unprivileged:stable-alpine`
NGINX 1.30.6 (created 2026-10-19). This also applies to DOCKER-045 and DOCKER-046.
Configure SPA `try_files $uri $uri/ /index.html;`, `Cache-Control: immutable`
on hashed `/assets/` only (`no-cache` on `index.html`), a local
`location = /__healthz` (COMPOSE-014), `/tmp` temp paths for `--read-only`
(DOCKER-045), and `STOPSIGNAL SIGQUIT` (DOCKER-046). Declare public `ARG VITE_*`
variables *after* `npm ci` and never pass secrets in `VITE_*` / `NEXT_PUBLIC_*`.

If you replace `/etc/nginx/nginx.conf` instead of `conf.d/default.conf`, the
image's own settings are gone. Set `pid /tmp/nginx.pid;` at the top level and the
five `*_temp_path` directives under `/tmp` inside `http {}`:

Source: https://github.com/nginx/docker-nginx-unprivileged/blob/2c14cd91735f/README.md#L53-L67

> To fix `nginx: [emerg] open() "/var/run/nginx.pid" failed (13: Permission denied)`, you have to specify a valid `pid` location by adding the line `pid /tmp/nginx.pid;` at the top level of your config.

The `*_temp_path` lines are `client_body_temp_path /tmp/client_temp;`,
`proxy_temp_path /tmp/proxy_temp_path;`, `fastcgi_temp_path /tmp/fastcgi_temp;`,
`uwsgi_temp_path /tmp/uwsgi_temp;` and `scgi_temp_path /tmp/scgi_temp;`.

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
