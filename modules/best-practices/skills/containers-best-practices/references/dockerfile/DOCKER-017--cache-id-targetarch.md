---
type: Best-Practice Rule
title: "Multi-platform builds: scope BuildKit cache IDs by `TARGETARCH`"
description: Scope BuildKit cache mount `id=` by `${TARGETARCH}` for multi-platform builds.
tags: [caching, multi-platform]
x-bp-when: cache-mount
---

**What.** When building for multiple platforms (`--platform linux/amd64,linux/arm64`),
include `${TARGETARCH}` in every `--mount=type=cache` `id=` so each arch
has its own cache slice. Otherwise concurrent multi-arch builds corrupt
each other's caches.

**Why.** Cache mount IDs default to the `target=` path, which is arch-blind,
and the default `sharing=shared` lets concurrent writers use one mount.
(Docker's docs document both but prescribe no per-arch `id=`; the
scoping is community practice derived from them.)
A single builder running both amd64 and arm64 stages simultaneously sees
both writing to the same cache mount — and the resulting state contains
native binaries from both architectures mixed together. Common failure
mode: arm64 `esbuild`, `sharp`, or compiled Python wheels end up in the
amd64 cache and segfault at install time on the next amd64 build.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie AS build
# declare inside the stage — predefined platform ARGs are not inherited from the global scope
ARG TARGETARCH

# good — cache scoped per arch
RUN --mount=type=cache,id=uv-${TARGETARCH},target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --locked --no-install-project

# remove docker-clean first per DOCKER-018
RUN rm -f /etc/apt/apt.conf.d/docker-clean \
 && echo 'Binary::apt::APT::Keep-Downloaded-Packages "true";' > /etc/apt/apt.conf.d/keep-cache
RUN --mount=type=cache,id=apt-cache-${TARGETARCH},target=/var/cache/apt,sharing=locked \
    --mount=type=cache,id=apt-lib-${TARGETARCH},target=/var/lib/apt,sharing=locked \
    DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends curl
```

`sharing=locked` (vs the default `sharing=shared`) ensures only one builder
writes at a time within a single arch — combine both for safety.

**When NOT to apply.** Single-platform builds — `TARGETARCH` is fine to
include defensively, but the bug it prevents won't occur. If you only
ever build linux/amd64 on a single runner, the unscoped form is harmless.
