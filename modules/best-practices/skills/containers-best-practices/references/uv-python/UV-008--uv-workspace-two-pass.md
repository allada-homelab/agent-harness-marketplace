---
type: Best-Practice Rule
title: "Workspace pattern: `--no-install-workspace` on pass 1, then `--locked` on pass 2"
description: "Workspace pattern: pass 1 uses `uv sync --frozen --no-install-workspace` (members not yet copied), pass 2 uses `uv sync --locked` after the source is in place."
tags: [workspaces, caching, lockfile]
x-bp-when: uv
---

**What.** Astral's [workspaces](https://docs.astral.sh/uv/concepts/workspaces/)
let one repo contain multiple `pyproject.toml` files (members) that share
a single `uv.lock`. The two-pass install (UV-002) needs an extra wrinkle:
pass 1 can't verify the lock (workspace members not yet copied), so use
`--no-install-workspace --frozen` for pass 1 and `--locked` for pass 2.

**Why.** `uv sync --locked` walks the workspace to verify the lockfile
covers every member's dependencies. In pass 1 you've only bind-mounted
the root `pyproject.toml` and `uv.lock`; members aren't there yet, so the
verification fails. `--frozen` skips the verification, letting pass 1
install external dependencies based on the lockfile alone.
`--no-install-workspace` skips trying to install any workspace member
(which would also fail — no source).

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/
ENV UV_LINK_MODE=copy
WORKDIR /app
# Redeclare in the stage, or the cache id is always uv-amd64 (UV-002).
ARG TARGETARCH

# Pass 1: external deps only. Workspace members not present, so --frozen.
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --frozen --no-install-workspace --no-dev

# Pass 2: copy everything, full sync with --locked verification.
COPY pyproject.toml uv.lock ./
COPY packages/ ./packages/
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    uv sync --locked --no-dev

ENV PATH="/app/.venv/bin:$PATH"
```

If you want to exclude a *specific* workspace member from sync (e.g. a
dev-only tool), use `--no-install-package <name>` in pass 2.

**When NOT to apply.** Non-workspace projects (single `pyproject.toml`,
no `[tool.uv.workspace]` block) — use UV-002 as written.
