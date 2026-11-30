---
type: Best-Practice Rule
title: Match `/app/target` cache-mount strategy to persistent vs. ephemeral CI builders and copy binaries out inside the same `RUN`
description: Cache-mount Cargo's registry and git directories (`$CARGO_HOME/registry` and `$CARGO_HOME/git`); when also mounting `/app/target` (persistent builders), share the identical mount across `cook` and `build` and copy the binary out inside the same `RUN`; on ephemeral CI with `type=gha,mode=max`, omit the `/app/target` cache mount so `cargo chef cook` persists as a Docker layer.
tags: [caching, ci]
x-bp-when: rust
---

**What.** Always cache-mount `/usr/local/cargo/registry` and
`/usr/local/cargo/git` (`sharing=locked`). Choose how to handle `/app/target`
based on your builder:
- **Persistent builders (local Docker, self-hosted runners, Depot):** Mount `--mount=type=cache,id=cargo-target-${TARGETARCH:-amd64},target=/app/target,sharing=locked` on **both** `cargo chef cook` and `cargo build`, AND copy the compiled binary out of `/app/target/release/` **inside the same `RUN`** (`&& cp /app/target/release/app /usr/local/bin/app`).
- **Ephemeral CI runners (`--cache-to type=gha,mode=max` / registry cache):** Omit the `/app/target` cache mount so `cargo chef cook` commits compiled dependencies into a normal Docker layer that BuildKit actually exports and restores across fresh runners.

**Why.** Three common Rust BuildKit traps:
1. Copying `/app/target/release/app` in a *later* `RUN` or `COPY --from=builder` fails with `No such file or directory` because the cache mount vanishes the instant `RUN` completes.
2. Mounting `/app/target` on `cargo chef cook` but forgetting the identical mount on `cargo build` gives `cargo build` an empty `target/` and recompiles every crate.
3. BuildKit's `--cache-to type=gha` does **not** export `--mount=type=cache` volumes (DOCKER-009), so mounting `/app/target` on ephemeral GitHub Actions runners causes every CI build to compile cold unless bridged with `buildkit-cache-dance`.

**How.** Persistent-builder form (note the in-`RUN` `cp`):

```dockerfile
ARG TARGETARCH
RUN --mount=type=cache,id=cargo-reg-${TARGETARCH:-amd64},target=/usr/local/cargo/registry,sharing=locked \
    --mount=type=cache,id=cargo-git-${TARGETARCH:-amd64},target=/usr/local/cargo/git,sharing=locked \
    --mount=type=cache,id=cargo-target-${TARGETARCH:-amd64},target=/app/target,sharing=locked \
    cargo chef cook --release --recipe-path recipe.json

COPY Cargo.toml Cargo.lock ./
COPY src/ ./src/
RUN --mount=type=cache,id=cargo-reg-${TARGETARCH:-amd64},target=/usr/local/cargo/registry,sharing=locked \
    --mount=type=cache,id=cargo-git-${TARGETARCH:-amd64},target=/usr/local/cargo/git,sharing=locked \
    --mount=type=cache,id=cargo-target-${TARGETARCH:-amd64},target=/app/target,sharing=locked \
    cargo build --release --locked --bin app \
 && cp /app/target/release/app /usr/local/bin/app
```

**When NOT to apply.** Never skip extracting the binary inside the same `RUN`
when `/app/target` is cache-mounted; the build will fail deterministically.
