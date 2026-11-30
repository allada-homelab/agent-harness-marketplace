# syntax=docker/dockerfile:1
# Multi-target (dev / prod) + Dev & CLI Tooling Dockerfile
# Demonstrates:
#   - Shared pinned base (`--target dev` vs `--target prod` with zero base drift)
#   - Installing Python CLIs via `uv tool install` onto PATH using `UV_TOOL_BIN_DIR` + `UV_TOOL_DIR` (UV-009)
#   - Copying prebuilt static binaries from digest-pinned OCI images (UV-001, SEC-010)
#   - Ephemeral tool mount (`RUN --mount=from=...` — DOCKER-041)
#   - Verified remote binary downloads via `ADD --checksum=sha256:...` (DOCKER-026, SEC-017)
#   - Keeping dev tools strictly out of the `prod` target (DOCKER-001, DOCKER-048)
#
# Usage:
#   docker buildx build --target dev  -t myapp:dev  .
#   docker buildx build --target prod -t myapp:prod .

# ---- Shared pinned runtime base ----
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
WORKDIR /app

# ---- Shared builder for application dependencies ----
FROM base AS prod-builder
ARG TARGETARCH

# Ephemeral mount pattern (DOCKER-041): uv is mounted ONLY for each RUN and never enters a layer
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=0 \
    UV_NO_MANAGED_PYTHON=1 \
    UV_LOCKED=1 \
    UV_NO_DEV=1 \
    UV_NO_EDITABLE=1

RUN --mount=from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490,source=/uv,target=/bin/uv \
    --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --no-install-project

COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN --mount=from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490,source=/uv,target=/bin/uv \
    --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    uv sync

# ---- Target 1: `dev` / CLI toolbox image (interactive tools, linters, dev deps) ----
FROM base AS dev
ARG TARGETARCH

# 1. Copy prebuilt static CLI binaries directly onto PATH from pinned OCI images (UV-001, SEC-010)
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/
COPY --from=mikefarah/yq:4@sha256:7834187596ad56fd5a81436114e0b0b9dd54c91bb43946d1f7145b2be5f9c3d2 /usr/bin/yq /usr/local/bin/yq

# 2. For remote binaries not published as OCI images, verify with `ADD --checksum=sha256:...`
#    instead of unverified `curl ... | sh` (DOCKER-026, SEC-017):
#    ADD --checksum=sha256:<exact-hex-digest> https://example.com/releases/tool-v1.2.3.tar.gz /tmp/tool.tar.gz

RUN DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends git tini \
 && rm -rf /var/lib/apt/lists/*

# Create non-root user and own empty dirs BEFORE installing tools (avoids overlayfs chown -R copy-up — DOCKER-040)
# Keep UV_TOOL_BIN_DIR outside UV_TOOL_DIR so `uv tool list` does not warn about a malformed 'bin' tool dir.
RUN groupadd --system --gid 10001 dev \
 && useradd --system --uid 10001 --gid 10001 --create-home --shell /bin/bash dev \
 && mkdir -p /opt/uv-tools /opt/uv-bin /app \
 && chown 10001:10001 /opt/uv-tools /opt/uv-bin /app

# 3. Install Python CLI tools as the non-root user onto PATH via UV_TOOL_BIN_DIR + uid/gid cache mount (UV-009, DOCKER-009)
USER 10001:10001
ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    UV_NO_MANAGED_PYTHON=1 \
    UV_TOOL_BIN_DIR=/opt/uv-bin \
    UV_TOOL_DIR=/opt/uv-tools \
    UV_CACHE_DIR=/tmp/uv-cache \
    PATH="/opt/uv-bin:$PATH"

RUN --mount=type=cache,id=uv-dev-${TARGETARCH:-amd64},target=/tmp/uv-cache,uid=10001,gid=10001,sharing=locked \
    uv tool install ruff==0.14.0 \
 && uv tool install mypy==1.18.2

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["bash"]

# ---- Target 2 (default): `prod` minimal hardened runtime (zero dev/CLI tools) ----
FROM base AS prod

RUN DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tini \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY --from=prod-builder --link --chown=10001:10001 /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "myapp"]

ARG IMAGE_SOURCE=""
ARG IMAGE_REVISION=""
ARG IMAGE_VERSION=""
LABEL org.opencontainers.image.source="${IMAGE_SOURCE}" \
      org.opencontainers.image.revision="${IMAGE_REVISION}" \
      org.opencontainers.image.version="${IMAGE_VERSION}"
