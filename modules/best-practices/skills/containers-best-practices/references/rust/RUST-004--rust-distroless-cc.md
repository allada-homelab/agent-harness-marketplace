---
type: Best-Practice Rule
title: Run glibc Rust binaries on `distroless/cc:nonroot`; pair static `musl` builds with a multithreaded allocator
description: Run default glibc Rust binaries on `gcr.io/distroless/cc-debian13:nonroot` (never `distroless/static`/`scratch`); pair static `musl` builds with `mimalloc` or `tikv-jemallocator`.
tags: [image-size, compatibility, performance]
x-bp-when: rust
---

**What.** Copy default GNU/glibc Rust binaries into
`gcr.io/distroless/cc-debian13:nonroot` (~20–25 MB; ships glibc, `libgcc_s`,
CA certs, `tzdata`, and UID/GID `65532:65532`). If you instead compile a
static `musl` binary (`--target x86_64-unknown-linux-musl`) to target
`gcr.io/distroless/static-debian13:nonroot` or `scratch`, pair it with a custom
global allocator (`mimalloc` or `tikv-jemallocator`).

**Why.** Default Rust binaries on Debian dynamically link `glibc` and
`libgcc_s.so` — copying them into `distroless/static` or `scratch` crashes
immediately on startup. Meanwhile, musl's default `malloc` suffers severe lock
contention under multithreaded async servers (Tokio/Actix/Axum), causing major
tail-latency regressions unless replaced by `mimalloc` or `jemalloc`.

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
