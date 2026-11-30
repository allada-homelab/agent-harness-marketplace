---
type: Best-Practice Rule
title: Set `--proxy-headers`, `--forwarded-allow-ips`, and `root_path` when running behind a proxy
description: Behind a proxy, run `uvicorn` with `--proxy-headers` + `--forwarded-allow-ips` (or `FORWARDED_ALLOW_IPS` env with `fastapi run`) and set `root_path`.
tags: [network, configuration]
x-bp-when: deploy
---

**What.** Behind nginx, Traefik, or a cloud load balancer, run
**`uvicorn`** directly with `--proxy-headers` and
`--forwarded-allow-ips` set to the proxy's IP/CIDR (or set
`FORWARDED_ALLOW_IPS` in the environment when launching via
`fastapi run`, since `fastapi run` does **not** accept a
`--forwarded-allow-ips` CLI flag). If the proxy strips a path prefix,
also set `--root-path /api/v1` (or `FastAPI(root_path=...)`).

**Why.** Without trusting forwarded headers, `request.url.scheme` reports
`http` even when the client used HTTPS — breaking redirect URLs and
`Secure`-cookie logic. Passing `--forwarded-allow-ips` to `fastapi run`
fails at startup (`No such option: --forwarded-allow-ips`) because
`fastapi-cli` does not expose that Uvicorn flag; it only reads
`FORWARDED_ALLOW_IPS` from the environment (while enabling
`--proxy-headers` by default). Without `root_path`, `/docs` requests the
OpenAPI schema from the wrong path and 404s through the proxy.

**How.**

```bash
# Preferred: invoke uvicorn directly with explicit proxy flags
uvicorn app.main:create_app --factory \
  --host 0.0.0.0 --port 8000 \
  --proxy-headers \
  --forwarded-allow-ips="203.0.113.0/24" \
  --root-path /api/v1

# Or if using fastapi-cli, pass FORWARDED_ALLOW_IPS via environment variable
FORWARDED_ALLOW_IPS="203.0.113.0/24" fastapi run app/main.py --root-path /api/v1
```

Set `--forwarded-allow-ips` / `FORWARDED_ALLOW_IPS` to specific proxy
addresses or CIDRs rather than `"*"` unless the app is network-isolated
and unreachable except through the proxy.

**When NOT to apply.** An app exposed directly with no proxy in front
needs neither flag — and don't set `--forwarded-allow-ips="*"` on a
directly-reachable app, since then any client can spoof its source IP and
scheme.
