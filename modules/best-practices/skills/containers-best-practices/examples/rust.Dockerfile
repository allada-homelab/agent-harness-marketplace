# syntax=docker/dockerfile:1
# Rust production service with cargo-chef + BuildKit cache mounts + distroless/cc:nonroot
# Demonstrates: pinned `lukemathwalker/cargo-chef` base (RUST-001), dual cargo + target
# cache mounts with mandatory in-RUN binary copy-out (RUST-002), `--locked` builds (RUST-003),
# `distroless/cc-debian13:nonroot` for glibc Rust binaries (RUST-004), self-contained
# `--healthcheck` (RUST-005), and post-RUN OCI labels (DOCKER-023).
#
# Note on ephemeral CI runners (RUST-002, DOCKER-009):
#   BuildKit `--cache-to type=gha,mode=max` does NOT export `--mount=type=cache` volumes.
#   On ephemeral GitHub Actions runners without `buildkit-cache-dance`, omit the
#   `target=/app/target` cache mount below so `cargo chef cook` commits compiled deps
#   into a standard Docker layer that `type=gha` exports across runs.
#
# Cargo.toml recommendation (RUST-003):
#   [profile.release]
#   strip = true
#   lto = "thin"

FROM lukemathwalker/cargo-chef:0.1.73-rust-1-slim-trixie@sha256:408652671cfc3f40ac020d354b0b819372299d2f37979d1b405490ec7fa4945e AS chef
WORKDIR /app

# ---- Stage 1: Compute dependency recipe (fast; ignores .rs logic edits unless deps change) ----
FROM chef AS planner
COPY Cargo.toml Cargo.lock ./
COPY src/ ./src/
RUN cargo chef prepare --recipe-path recipe.json

# ---- Stage 2: Cook dependencies, then compile release binary ----
FROM chef AS builder
ARG TARGETARCH
COPY --from=planner /app/recipe.json recipe.json

# Pass 1: compile third-party crates only (RUST-001, RUST-002)
RUN --mount=type=cache,id=cargo-reg-${TARGETARCH:-amd64},target=/usr/local/cargo/registry,sharing=locked \
    --mount=type=cache,id=cargo-git-${TARGETARCH:-amd64},target=/usr/local/cargo/git,sharing=locked \
    --mount=type=cache,id=cargo-target-${TARGETARCH:-amd64},target=/app/target,sharing=locked \
    cargo chef cook --release --recipe-path recipe.json

# Pass 2: build application binary with the EXACT SAME cache mounts and copy binary OUT
# before the RUN ends (cache mounts vanish after RUN — RUST-002, RUST-003).
COPY Cargo.toml Cargo.lock ./
COPY src/ ./src/
RUN --mount=type=cache,id=cargo-reg-${TARGETARCH:-amd64},target=/usr/local/cargo/registry,sharing=locked \
    --mount=type=cache,id=cargo-git-${TARGETARCH:-amd64},target=/usr/local/cargo/git,sharing=locked \
    --mount=type=cache,id=cargo-target-${TARGETARCH:-amd64},target=/app/target,sharing=locked \
    cargo build --release --locked --bin app \
 && cp /app/target/release/app /usr/local/bin/app

# ---- Final minimal runtime stage (~20-25 MB; ships glibc + libgcc_s + certs + tzdata) ----
# Use `distroless/cc` for default glibc Rust binaries (never `distroless/static` or `scratch`).
# For static musl builds (`distroless/static`), pair with mimalloc/jemalloc (RUST-004).
FROM gcr.io/distroless/cc-debian13:nonroot@sha256:29ee70762214fe8190cea04ef1c0a84a8365879e047ce8f911ae5a5ab2355fa2 AS final

COPY --from=builder --link --chown=65532:65532 /usr/local/bin/app /usr/local/bin/app

USER 65532:65532
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD ["/usr/local/bin/app", "--healthcheck"]

ENTRYPOINT ["/usr/local/bin/app"]

ARG IMAGE_SOURCE=""
ARG IMAGE_REVISION=""
ARG IMAGE_VERSION=""
LABEL org.opencontainers.image.source="${IMAGE_SOURCE}" \
      org.opencontainers.image.revision="${IMAGE_REVISION}" \
      org.opencontainers.image.version="${IMAGE_VERSION}"
