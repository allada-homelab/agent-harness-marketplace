---
type: Best-Practice Rule
title: Always pass `--locked` and strip release binaries
description: Always pass `--locked` to `cargo build --release --locked` and strip release binaries (`strip = true` in `[profile.release]`).
tags: [lockfile, reproducibility, image-size]
x-bp-when: rust
generated: {by: "process:rules-sweep", at: "2026-12-21T14:55:17.108234Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:55:17.108234Z", x-bp-against: "cargo@6467ce41c65e, cargo-chef image 0.1.78; Docker Engine 29.9.0, buildx v0.38.0, Compose v5.6.0"}
---

**What.** Pass `--locked` to `cargo build --release --locked` so Cargo fails if
`Cargo.lock` is out of date, and enable `strip = true` in `Cargo.toml`'s
`[profile.release]` (or run `strip` in the builder).

**Why.** Without `--locked`, Cargo silently updates `Cargo.lock` inside the
container build and ships unreviewed crate versions. Cargo 1.77+ strips
debuginfo from release builds by default (when `debug = false`), and setting
`strip = true` additionally strips ELF symbol tables for a further ~10–25%
binary size reduction. In a workspace, `[profile.*]` tables in member manifests
are ignored, so `strip`/`lto` placed there do nothing (cargo prints only a
warning):

Source: https://github.com/rust-lang/cargo/blob/6467ce41c65e55eaef372dbd8bb1ad48fc1988c0/doc/book/src/reference/profiles.md#L21-L23

> Cargo only looks at the profile settings in the `Cargo.toml` manifest at the
> root of the workspace.

Observed on Docker Engine 29.9.0 with the cargo-chef 0.1.78 image: a member
crate's `strip = true` printed `warning: profiles for the non root package will
be ignored, specify profiles at the workspace root` and the binary kept its
`.symtab`; the same setting in the workspace root `Cargo.toml` removed it.

**How.**

```toml
# Cargo.toml at the workspace root (profiles in member crates or dependencies are ignored)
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
