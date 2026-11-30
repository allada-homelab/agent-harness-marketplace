# syntax=docker/dockerfile:1
# Polyglot full-stack service: React/Vite frontend + Python/uv backend in one image
# Demonstrates: parallel BuildKit DAG (frontend-builder & backend-builder execute concurrently
# with narrow subtree copies so edits to one never invalidate the other — DOCKER-043),
# distroless uv two-pass sync (UV-001, UV-002, UV-006), zero Node/npm in final image,
# non-root USER + tini + read-only rootfs ready (DOCKER-005, DOCKER-006, DOCKER-045),
# and post-RUN OCI labels (DOCKER-023).
#
# Expected repo layout:
#   frontend/  (package.json, package-lock.json, vite.config.ts, src/, ...)
#   backend/   (pyproject.toml, uv.lock, README.md, src/, ...)

# ---- Branch A: Frontend builder (runs concurrently with backend-builder — DOCKER-043) ----
FROM node:24-trixie-slim@sha256:4d00acb4bcc42c454c4eb801526f7ad7f772ea3bd4fd168c5cc2e384abcbb9d4 AS frontend-builder
ARG TARGETARCH
WORKDIR /web

# Bind-mount ONLY frontend manifests (never broad `COPY . .`, which breaks cache isolation)
RUN --mount=type=cache,id=npm-${TARGETARCH:-amd64},target=/root/.npm,sharing=locked \
    --mount=type=bind,source=frontend/package.json,target=package.json \
    --mount=type=bind,source=frontend/package-lock.json,target=package-lock.json \
    npm ci --no-audit --no-fund

COPY frontend/package.json frontend/tsconfig.json frontend/vite.config.ts frontend/index.html ./
COPY frontend/public/ ./public/
COPY frontend/src/ ./src/
RUN npm run build

# ---- Branch B: Python/uv backend builder (runs concurrently with frontend-builder) ----
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS python-base
WORKDIR /app

FROM python-base AS backend-builder
ARG TARGETARCH

COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /uvx /bin/

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=0 \
    UV_NO_MANAGED_PYTHON=1 \
    UV_LOCKED=1 \
    UV_NO_DEV=1 \
    UV_NO_EDITABLE=1

RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    --mount=type=bind,source=backend/uv.lock,target=uv.lock \
    --mount=type=bind,source=backend/pyproject.toml,target=pyproject.toml \
    uv sync --no-install-project

COPY backend/pyproject.toml backend/uv.lock backend/README.md ./
COPY backend/src/ ./src/
RUN --mount=type=cache,id=uv-${TARGETARCH:-amd64},target=/root/.cache/uv,sharing=locked \
    uv sync

# ---- Final minimal runtime stage: merges ONLY venv + compiled static assets ----
FROM python-base AS final

RUN DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tini \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

COPY --from=backend-builder --link --chown=10001:10001 /app/.venv /app/.venv
COPY --from=frontend-builder --link --chown=10001:10001 /web/dist /app/static

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    STATIC_DIR="/app/static"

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
