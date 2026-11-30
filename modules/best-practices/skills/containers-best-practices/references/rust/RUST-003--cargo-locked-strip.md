---
type: Best-Practice Rule
title: Always pass `--locked` and strip release binaries
description: Always pass `--locked` to `cargo build --release --locked` and strip release binaries (`strip = true` in `[profile.release]`).
tags: [lockfile, reproducibility, image-size]
x-bp-when: rust
---

**What.** Pass `--locked` to `cargo build --release --locked` so Cargo fails if
`Cargo.lock` is out of date, and enable `strip = true` in `Cargo.toml`'s
`[profile.release]` (or run `strip` in the builder).

**Why.** Without `--locked`, Cargo silently updates `Cargo.lock` inside the
container build and ships unreviewed crate versions. Cargo 1.77+ strips
debuginfo from release builds by default (when `debug = false`), and setting
`strip = true` additionally strips ELF symbol tables for a further ~10–25%
binary size reduction.

**How.**

```toml
# Cargo.toml
[profile.release]
strip = true
lto = "thin"
```

```dockerfile
RUN cargo build --release --locked --bin app
```

**When NOT to apply.** Debug images where you need full DWARF symbols inside
the container binary for `gdb`/`lldb` or symbolicated flamegraphs (consider
`strip = "debuginfo"` or archiving `.dwp`/debug symbols in CI instead).
