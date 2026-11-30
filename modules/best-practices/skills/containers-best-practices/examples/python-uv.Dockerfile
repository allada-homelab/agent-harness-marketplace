# syntax=docker/dockerfile:1
# Python + uv production service (recommended Python default)
# Demonstrates: shared base stage (UV-014), distroless uv copy (UV-001),
# two-pass bind-mount sync + cache mount (UV-002, DOCKER-009, DOCKER-017, DOCKER-035),
# non-editable venv-only runtime (UV-006), COPY --link --chown (DOCKER-016, DOCKER-040),
# tini PID 1 + non-root USER (DOCKER-005, DOCKER-006, UV-013), read-only rootfs ready
# (DOCKER-045), zero-dep HEALTHCHECK (DOCKER-007), and post-RUN OCI labels (DOCKER-023).

# Shared pinned base so builder and final have identical /usr/local/bin/python3 (UV-014, DOCKER-047)
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
WORKDIR /app

# ---- Builder stage (discarded from final image) ----
FROM base AS builder
ARG TARGETARCH

# Copy static uv binary directly onto PATH (/bin/) from Astral's distroless image (UV-001, SEC-010)
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/

# Builder-wide uv defaults (UV-003, UV-004, UV-006, UV-007, UV-010, UV-014)
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=0 \
    UV_NO_MANAGED_PYTHON=1 \
    UV_LOCKED=1 \
    UV_NO_DEV=1 \
    UV_NO_EDITABLE=1

# Pass 1: third-party dependencies only (bind-mounted manifests never enter the layer — UV-002, DOCKER-035)
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --no-install-project

# Pass 2: install the project itself as a non-editable wheel into /app/.venv (UV-002, UV-006)
# Include README.md / license files referenced by pyproject.toml.
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    uv sync

# ---- Final minimal runtime stage ----
FROM base AS final

# Install tini for proper PID 1 signal forwarding and zombie reaping (DOCKER-006, DOCKER-019, DOCKER-020)
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tini \
 && rm -rf /var/lib/apt/lists/*

# Create dedicated non-root system user with explicit numeric UID/GID (DOCKER-005)
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

# Copy ONLY the pre-built venv — no uv, no source tree, zero chown layer duplication (UV-006, DOCKER-016, DOCKER-040)
COPY --from=builder --link --chown=10001:10001 /app/.venv /app/.venv

# Put venv on PATH; pre-compiled .pyc + PYTHONDONTWRITEBYTECODE=1 keeps rootfs read-only ready (UV-013, DOCKER-045)
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

USER 10001:10001
EXPOSE 8000

# Zero-dependency liveness probe — no curl/wget needed (DOCKER-007, DOCKER-048)
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]

# Direct exec-form entrypoint behind tini — never `uv run` in production (DOCKER-013, UV-013)
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "myapp"]

# OCI labels placed AFTER the last RUN so per-commit ARGs never bust build cache (DOCKER-023)
ARG IMAGE_SOURCE=""
ARG IMAGE_REVISION=""
ARG IMAGE_VERSION=""
LABEL org.opencontainers.image.source="${IMAGE_SOURCE}" \
      org.opencontainers.image.revision="${IMAGE_REVISION}" \
      org.opencontainers.image.version="${IMAGE_VERSION}"
