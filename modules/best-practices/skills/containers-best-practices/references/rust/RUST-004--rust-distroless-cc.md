---
type: Best-Practice Rule
title: Run glibc Rust binaries on `distroless/cc:nonroot`; pair static `musl` builds with a multithreaded allocator
description: Run default glibc Rust binaries on `gcr.io/distroless/cc-debian13:nonroot` (never `distroless/static`/`scratch`); pair static `musl` builds with `mimalloc` or `tikv-jemallocator`.
tags: [image-size, compatibility, performance]
x-bp-when: rust
generated: {by: "process:rules-sweep", at: "2026-12-21T14:55:16.980431Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:55:16.980431Z", x-bp-against: "cargo-chef@dd01a86e7427 (v0.1.78); Docker Engine 29.9.0, buildx v0.38.0, Compose v5.6.0"}
---

**What.** Copy default GNU/glibc Rust binaries into
`gcr.io/distroless/cc-debian13:nonroot` (~20–25 MB; ships glibc, `libgcc_s`,
CA certs, `tzdata`, and UID/GID `65532:65532`). If you instead compile a
static `musl` binary (`--target x86_64-unknown-linux-musl`) to target
`gcr.io/distroless/static-debian13:nonroot` or `scratch`, pair it with a custom
global allocator (`mimalloc` or `tikv-jemallocator`). With `cargo-chef`, pass the
same `--target x86_64-unknown-linux-musl` (or the aarch64 triple) to both
`cargo chef cook` and `cargo build`, and copy the binary from
`target/<triple>/release/`, not `target/release/`.

**Why.** Default Rust binaries on Debian dynamically link `glibc` and
`libgcc_s.so` — copying them into `distroless/static` or `scratch` crashes
immediately on startup. Meanwhile, musl's default `malloc` suffers severe lock
contention under multithreaded async servers (Tokio/Actix/Axum), causing major
tail-latency regressions unless replaced by `mimalloc` or `jemalloc`.
`cargo chef cook` without `--target` caches host-target artifacts that the cross
build ignores:

Source: https://github.com/LukeMathWalker/cargo-chef/blob/dd01a86e7427fe2ceebf0eec13d0c6ad7c21def8/README.md#L196-L199

> # Notice that we are specifying the --target flag!
> RUN cargo chef cook --release --target x86_64-unknown-linux-musl --recipe-path recipe.json
> COPY . .
> RUN cargo build --release --target x86_64-unknown-linux-musl --bin app

Observed on Docker Engine 29.9.0 with the cargo-chef 0.1.78 image: `cook`
without `--target` then a musl build compiled `itoa` twice; the same `--target`
on both compiled it once.

**How.**

```dockerfile
FROM gcr.io/distroless/cc-debian13:nonroot@sha256:29ee70762214fe8190cea04ef1c0a84a8365879e047ce8f911ae5a5ab2355fa2 AS final
COPY --from=builder --link --chown=65532:65532 /usr/local/bin/app /usr/local/bin/app
USER 65532:65532
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/app"]
```

**When NOT to apply.** Binaries that dynamically link extra system C libraries
(`libpq`, `libssl` rather than `rustls`) — use `debian:trixie-slim` with only
those runtime `.so` packages installed (DOCKER-044). Prefer `rustls` over
`openssl-sys` in Rust services to avoid OpenSSL C-library coupling altogether.
