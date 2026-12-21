---
type: Best-Practice Rule
title: Choose uv's CA store explicitly in every stage that runs uv
description: Set `UV_TLS_CA_STORE=bundled` or `system` in every Dockerfile stage that runs uv against an index or a Python download; with `system`, install `ca-certificates` in that stage, since slim and distroless bases lack a system store.
tags: [multi-stage, network, environment-variables]
x-bp-when: uv
x-bp-requires: uv>=0.13.17
generated: {by: "process:rules-sweep", at: "2026-12-21T14:08:45.042449Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:38.569530Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0; buildx v0.38.0; Compose v5.6.0"}
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:45.042449Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0; buildx v0.38.0; Compose v5.6.0"}
---

**What.** Any stage that runs uv against a package index or a Python
download (`uv sync`, `uv pip install`, `uv tool install`, `uv python
install`) sets `ENV UV_TLS_CA_STORE=bundled` or `ENV UV_TLS_CA_STORE=system`
rather than relying on the platform default. With `system`, that same
stage installs `ca-certificates` (`apt-get install -y --no-install-recommends
ca-certificates && rm -rf /var/lib/apt/lists/*` per DOCKER-020, or `apk add
--no-cache ca-certificates` per DOCKER-042). Use `bundled` for slim,
distroless or `scratch` stages that have no system store
(`debian:trixie-slim`, `ubuntu:24.04`, `ghcr.io/astral-sh/uv:debian-slim`).
uv 0.11.0 to 0.13.16 spell the setting `UV_SYSTEM_CERTS`; see UVP-082 for the
spelling, the proxy case (`system` plus a corporate root) and the full
store semantics rather than restating them here.

**Why.** On Linux uv defaults to its bundled Mozilla roots, but the docs say
that may change. Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/guides/integration/docker.md

> On Linux, uv uses bundled Mozilla roots
> by default.
> However, a future release may prefer the system certificate authority (CA) store on Linux,
> matching uv's behavior on macOS and Windows. We recommend being explicit about your choice of CA.

Container bases are where an implicit default breaks: the same page says
"Common base images such as `ubuntu:24.04` and `debian:trixie-slim` can lack a system CA
store." A stage that works today fails when the default flips, or today
under `UV_TLS_CA_STORE=system` or `--preview-features system-certs-default`,
because uv then finds no roots at all.

Observed on Docker Engine 29.9.0 / buildx v0.38.0, building
`debian:trixie-slim` with uv copied from `ghcr.io/astral-sh/uv:0.14.0` and
`uv pip install --no-cache --reinstall six` in a fresh venv (`/etc/ssl/certs/ca-certificates.crt`
absent):

| Setting in the stage | Exit code |
|---|---|
| none (default) | 0 |
| `UV_TLS_CA_STORE=system` | 1 (hint: install `ca-certificates`, or use `--tls-ca-store bundled`) |
| `--preview-features system-certs-default` | 1 (same hint) |
| `UV_TLS_CA_STORE=bundled` + the preview | 0 |
| `UV_TLS_CA_STORE=system` after `apt-get install ca-certificates` | 0 |

A first run without `--reinstall` falsely passed every row, because the
default row had already installed `six` and the later runs never touched the
network; reproduce with `--reinstall`.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

# slim base, no system store: keep uv's bundled roots, on purpose
FROM debian:trixie-slim AS build
COPY --from=uv /uv /uvx /bin/
ENV UV_TLS_CA_STORE=bundled
RUN uv sync --locked

# system store wanted (e.g. a corporate root added to the OS store)
FROM debian:trixie-slim AS build-system
COPY --from=uv /uv /uvx /bin/
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
ENV UV_TLS_CA_STORE=system
RUN uv sync --locked
```

A reviewer can grep each stage that runs uv for `UV_TLS_CA_STORE` (or
`--tls-ca-store`) and, where it is `system`, for a `ca-certificates`
install in the same stage. A stage that only copies the uv binary and the
finished venv does not run uv and needs nothing. For a `scratch` stage that
does run uv, use `bundled`; for copying a CA file into `scratch` for a
compiled binary, see GOC-004.

**When NOT to apply.** Stages and final images that never run uv (a runtime
stage that only receives the copied venv). A repo that must also run on uv
older than 0.13.17 uses the older `UV_SYSTEM_CERTS` spelling (UVP-082)
instead of `UV_TLS_CA_STORE`.
