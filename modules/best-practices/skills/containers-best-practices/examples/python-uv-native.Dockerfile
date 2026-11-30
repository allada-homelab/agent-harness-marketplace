# syntax=docker/dockerfile:1
# Python + uv service with native C-extension build dependencies (e.g., psycopg, Pillow, lxml)
# Demonstrates: full official image strictly for building (DOCKER-044), apt docker-clean
# removal + Keep-Downloaded-Packages + locked BuildKit apt cache mounts (DOCKER-018,
# DOCKER-019, DOCKER-020, DOCKER-037), separating `-dev` headers in builder from minimal
# runtime `.so` libraries in a non-full slim final stage (DOCKER-044).

# ---- Builder stage: FULL official image is fine ONLY for building (never final — DOCKER-044) ----
# python:3.13-trixie already includes gcc, make, git, and common build tooling.
FROM python:3.13-trixie@sha256:f25cbd3f7c73c28bdcab476c93c93a2ec90970a8f5b8a7810533654207822390 AS builder
ARG TARGETARCH
WORKDIR /app

# Configure apt to keep downloaded .deb files for BuildKit cache mounts (DOCKER-018)
RUN rm -f /etc/apt/apt.conf.d/docker-clean \
 && echo 'Binary::apt::APT::Keep-Downloaded-Packages "true";' > /etc/apt/apt.conf.d/keep-cache

# Install ONLY build-time `-dev` headers using locked apt cache mounts (DOCKER-009, DOCKER-018, DOCKER-020)
# Note: do NOT run `rm -rf /var/lib/apt/lists/*` inside a cache-mounted step!
RUN --mount=type=cache,id=apt-cache-${TARGETARCH:-amd64},target=/var/cache/apt,sharing=locked \
    --mount=type=cache,id=apt-lib-${TARGETARCH:-amd64},target=/var/lib/apt,sharing=locked \
    DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      libpq-dev \
      pkg-config

# Copy uv binary onto PATH from distroless image (UV-001)
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=0 \
    UV_NO_MANAGED_PYTHON=1 \
    UV_LOCKED=1 \
    UV_NO_DEV=1 \
    UV_NO_EDITABLE=1

# Pass 1: compile & install third-party deps (including C extensions)
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --no-install-project

# Pass 2: install project non-editably into /app/.venv
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    uv sync

# ---- Final stage: NON-FULL slim image with ONLY runtime `.so` libraries (DOCKER-044) ----
# Matches python:3.13-trixie's Python minor & /usr/local/bin/python3 path.
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS final
WORKDIR /app

# Mode B (no cache mount) shown here: single RUN with update + install --no-install-recommends + list cleanup
# Ships only `libpq5` (runtime .so) and `tini` — zero compilers, zero `-dev` headers (DOCKER-019, DOCKER-020, DOCKER-044)
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      libpq5 \
      tini \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY --from=builder --link --chown=10001:10001 /app/.venv /app/.venv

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
