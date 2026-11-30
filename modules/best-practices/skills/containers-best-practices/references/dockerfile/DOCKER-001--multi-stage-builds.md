---
type: Best-Practice Rule
title: Use multi-stage builds for compiled or dependency-heavy apps
description: Use multi-stage builds for any compiled or dependency-heavy app.
tags: [multi-stage, image-size]
x-bp-when: dockerfile
---

**What.** Split the build into stages: a `builder` stage with full toolchains
(compilers, dev headers, package manager caches), and a small `final` stage
that `COPY --from=builder` pulls only the artifacts it needs.

**Why.** Single-stage images carry every build dependency forever — gcc, npm
caches, `.git`, test fixtures, sometimes credentials. Real failure mode:
shipping a 1.4GB Node image to production because `node_modules` includes
devDependencies and the build toolchain. Multi-stage trims to the runtime
essentials and shrinks attack surface.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
WORKDIR /app

FROM base AS builder
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/
ENV UV_LINK_MODE=copy UV_NO_DEV=1 UV_NO_EDITABLE=1 UV_LOCKED=1
# Deps only: installing the project itself needs its source (UV-002)
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --no-install-project
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN --mount=type=cache,target=/root/.cache/uv,sharing=locked \
    uv sync

FROM base AS final
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=builder --link --chown=10001:10001 /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"
USER 10001:10001
ENTRYPOINT ["python", "-m", "src.main"]
```

**When NOT to apply.** Pure interpreted single-file scripts with no
dependencies, throwaway debug images, or when you genuinely need the build
tools at runtime (uncommon — usually a sign something is wrong).
