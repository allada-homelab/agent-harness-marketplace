# syntax=docker/dockerfile:1
# =============================================================================
# LEGACY FALLBACK: Plain Python + pip (UV-015)
#
# STRONGLY RECOMMENDED: Migrate to `uv` (see python-uv.Dockerfile)!
#   - 10-100x faster dependency resolution & installs
#   - Cross-platform hash-pinned lockfile (uv.lock) out of the box
#   - First-class --no-install-project, --no-editable, --compile-bytecode
#   - Distroless single-binary install with zero pip/setuptools CVE surface
#
# Use this template ONLY for legacy repositories that cannot yet adopt uv.
# =============================================================================

# Shared pinned base so builder and final share /usr/local/bin/python3 (DOCKER-047)
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS base
WORKDIR /app

# ---- Builder stage ----
FROM base AS builder
ARG TARGETARCH

# Create an isolated venv and put it on PATH; disable pointless pip version checks (UV-015)
# IMPORTANT: Do NOT set PIP_NO_CACHE_DIR=1 when using a BuildKit cache mount (it disables the cache!).
# Never run `pip install --upgrade pip` on every build (DOCKER-048).
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Pass 1: third-party dependencies only (bind-mount hash-pinned requirements.txt — DOCKER-035, UV-015)
# Generate hash-pinned requirements with `pip-compile --generate-hashes` (or migrate to `uv lock`).
RUN --mount=type=cache,id=pip-${TARGETARCH:-amd64},target=/root/.cache/pip,sharing=locked \
    --mount=type=bind,source=requirements.txt,target=requirements.txt \
    pip install --require-hashes -r requirements.txt

# Pass 2: install local package non-editably, pre-compile bytecode, and strip installer CVEs.
# Omit `--no-build-isolation` unless build backends (e.g., hatchling/setuptools) are pre-installed in /opt/venv.
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN --mount=type=cache,id=pip-${TARGETARCH:-amd64},target=/root/.cache/pip,sharing=locked \
    pip install --no-deps . \
 && python -m compileall -q /opt/venv \
 && pip uninstall -y pip setuptools wheel

# ---- Final minimal runtime stage ----
FROM base AS final

RUN DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tini \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

# Copy ONLY the pre-built venv (no pip, no source tree — DOCKER-016, DOCKER-040)
COPY --from=builder --link --chown=10001:10001 /opt/venv /opt/venv

ENV PATH="/opt/venv/bin:$PATH" \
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
