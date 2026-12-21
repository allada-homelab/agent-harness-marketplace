---
type: Best-Practice Rule
title: Use `cargo-chef` (pinned base image) to cache Rust dependencies separately from source
description: Use `cargo-chef` (pinned `lukemathwalker/cargo-chef` base) to cache Rust dependencies (`prepare` → `cook`) separately from source edits.
tags: [caching, build-performance]
x-bp-when: rust
generated: {by: "process:defect-fix", at: "2026-12-21T04:34:05.144178Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:34:05.144178Z", x-bp-against: "docker build on Engine 29.9.0 with cargo-chef 0.1.73 image: workspace+build.rs repro fails, fix builds"}
sources:
  - {id: "cargo-chef-readme", resource: "https://github.com/LukeMathWalker/cargo-chef/blob/main/README.md"}
---

**What.** Split Rust Docker builds into `planner` (`cargo chef prepare`),
dependency cooking (`cargo chef cook --release`), and final compilation
(`cargo build --release --locked`), using a pinned `lukemathwalker/cargo-chef`
base image so `planner` and `builder` share the exact `rustc`/`cargo` version
without compiling `cargo-chef` from source on every cold build.

**Why.** Cargo requires `src/` to compile dependencies, so naive
`COPY Cargo.toml Cargo.lock` fails and `COPY . .` → `cargo build --release`
recompiles every crate on every 1-line `.rs` change (5–15 minutes per rebuild).
Installing `cargo-chef` via `RUN cargo install cargo-chef` wastes another 2–4
minutes on every cold build.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM lukemathwalker/cargo-chef:0.1.73-rust-1-slim-trixie@sha256:408652671cfc3f40ac020d354b0b819372299d2f37979d1b405490ec7fa4945e AS chef
WORKDIR /app

FROM chef AS planner
# Whole tree (keep target/ in .dockerignore): the recipe needs every workspace member, build.rs and bench/example target
COPY . .
RUN cargo chef prepare --recipe-path recipe.json

FROM chef AS builder
COPY --from=planner /app/recipe.json recipe.json
# Cook dependencies (cached unless Cargo.toml / Cargo.lock deps change)
RUN --mount=type=cache,id=cargo-reg,target=/usr/local/cargo/registry,sharing=locked \
    --mount=type=cache,id=cargo-git,target=/usr/local/cargo/git,sharing=locked \
    cargo chef cook --release --recipe-path recipe.json

COPY . .
RUN --mount=type=cache,id=cargo-reg,target=/usr/local/cargo/registry,sharing=locked \
    --mount=type=cache,id=cargo-git,target=/usr/local/cargo/git,sharing=locked \
    cargo build --release --locked --bin app
```

**When NOT to apply.** Tiny crates with 0–3 dependencies where full compiles
take under 10 seconds, or CI pipelines that compile natively on the runner
(with `Swatinem/rust-cache`) and `COPY` the prebuilt binary into a minimal
runtime image.
