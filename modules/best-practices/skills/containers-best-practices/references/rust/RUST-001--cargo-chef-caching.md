---
type: Best-Practice Rule
title: Use `cargo-chef` (pinned base image) to cache Rust dependencies separately from source
description: Use `cargo-chef` (pinned `lukemathwalker/cargo-chef` base) to cache Rust dependencies (`prepare` → `cook`) separately from source edits.
tags: [caching, build-performance]
x-bp-when: rust
generated: {by: "process:rules-sweep", at: "2026-12-21T14:55:16.847124Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:34:05.144178Z", x-bp-against: "docker build on Engine 29.9.0 with cargo-chef 0.1.73 image: workspace+build.rs repro fails, fix builds"}
  - {by: "process:rules-sweep", at: "2026-12-21T14:55:16.847124Z", x-bp-against: "cargo-chef@dd01a86e7427 (v0.1.78); Docker Engine 29.9.0, buildx v0.38.0, Compose v5.6.0"}
sources:
  - {id: "cargo-chef-readme", resource: "https://github.com/LukeMathWalker/cargo-chef/blob/dd01a86e7427fe2ceebf0eec13d0c6ad7c21def8/README.md"}
---

**What.** Split Rust Docker builds into `planner` (`cargo chef prepare`),
dependency cooking (`cargo chef cook --release`), and final compilation
(`cargo build --release --locked`), using a pinned `lukemathwalker/cargo-chef`
base image so `planner` and `builder` share the exact `rustc`/`cargo` version
without compiling `cargo-chef` from source on every cold build. Derive
`planner` and `builder` from one `chef` stage so every stage uses the same Rust
toolchain.

**Why.** Cargo requires `src/` to compile dependencies, so naive
`COPY Cargo.toml Cargo.lock` fails and `COPY . .` → `cargo build --release`
recompiles every crate on every 1-line `.rs` change (5–15 minutes per rebuild).
Installing `cargo-chef` via `RUN cargo install cargo-chef` wastes another 2–4
minutes on every cold build; when the prebuilt image cannot be used, install it
with `RUN cargo install --locked cargo-chef` so its own dependencies resolve
from its published `Cargo.lock`. A different Rust version in any stage
invalidates the cooked dependencies:

Source: https://github.com/LukeMathWalker/cargo-chef/blob/dd01a86e7427fe2ceebf0eec13d0c6ad7c21def8/README.md#L139-L141

> **You must use the same Rust version in all stages**
> If you use a different Rust version in one of the stages
> caching will not work as expected.

The `--locked` install form is the one the README uses throughout:

Source: https://github.com/LukeMathWalker/cargo-chef/blob/dd01a86e7427fe2ceebf0eec13d0c6ad7c21def8/README.md#L187

> RUN cargo install --locked cargo-chef

**How.**

```dockerfile
# syntax=docker/dockerfile:1
FROM lukemathwalker/cargo-chef:0.1.78-rust-1-slim-trixie@sha256:180306e1fe8da9ccc36de463beaf969e4f6d7bd84602fe6741b8f3bfc21c0fa6 AS chef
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
