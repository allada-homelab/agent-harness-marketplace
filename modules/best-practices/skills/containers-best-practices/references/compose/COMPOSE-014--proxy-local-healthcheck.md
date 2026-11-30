---
type: Best-Practice Rule
title: Use a local-only healthcheck endpoint for reverse proxies
description: Reverse-proxy healthchecks hit a *local* endpoint (e.g. nginx `location = /__healthz`), not a path that proxies upstream — otherwise backend slowness restarts the proxy.
tags: [health-checks, network]
x-bp-when: compose
---

**What.** A reverse proxy's healthcheck should hit a path the proxy
itself answers (e.g. nginx `location = /__healthz { return 200; }`), not
a path that proxies through to an upstream.

**Note on status.** This is a **community-recommended pattern**, not
explicit Docker / nginx documentation guidance. The strongest evidence
that it's the right approach: Traefik ships a purpose-built
[`/ping` endpoint](https://doc.traefik.io/traefik/operations/ping/) for
exactly this use, Envoy ships [`/ready`](https://www.envoyproxy.io/docs/envoy/latest/operations/admin#get--ready)
on its admin port for the same reason, and HAProxy has stats-page
liveness. The proxy projects designed first-class endpoints to support
this pattern — so it's *de facto* official even when not labeled as
such.

**Why.** If the proxy's healthcheck proxies to the backend, then *backend*
slowness or downtime fails the *proxy* healthcheck — the proxy gets
restarted, drops its connection pool, and amplifies the original
incident. The proxy itself is fine; you just punished it for a problem
it can't fix.

**How.** nginx side (in the config file or `configs:` block):

```nginx
location = /__proxy_healthz {
    access_log off;          # keep healthcheck noise out of logs
    return 200 "ok\n";
}
```

Compose side. The official `nginx:*-alpine` images ship `curl` and
BusyBox `wget` (with `--spider`), so either works as the probe; checked
2026-11-25 on `nginx:alpine` (nginx 1.31.10, curl 8.23.0) and
`nginx:1.27-alpine`. Check `which curl wget` in any other base image
before you rely on a probe binary.

```yaml
services:
  proxy:
    image: nginx:1.31-alpine
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1/__proxy_healthz"]
      interval: 10s
      timeout: 3s
      retries: 3
      start_period: 5s
```

For Traefik / Envoy, use their built-in endpoints — no shell probe
needed:

```yaml
# Traefik
traefik:
  command: ["--ping=true"]
  healthcheck:
    test: ["CMD", "traefik", "healthcheck", "--ping"]

# Envoy
envoy:
  healthcheck:
    test: ["CMD", "curl", "-fsS", "http://127.0.0.1:9901/ready"]
```

Two extras worth noting:

- `access_log off` keeps the healthcheck out of access logs (saves disk + signal-to-noise).
- Use a path obscure enough to not collide with the app (`/__proxy_healthz`, not `/health`).

**When NOT to apply.** When you *want* to detect upstream-coupling at the
proxy layer (rare — usually that's a separate observability concern).
Then make sure the proxy's restart behavior won't make things worse.
