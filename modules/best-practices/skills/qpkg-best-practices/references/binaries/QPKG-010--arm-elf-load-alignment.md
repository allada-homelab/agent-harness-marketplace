---
type: Best-Practice Rule
title: Check ARM ELF `LOAD` segment alignment
description: Check ARM ELF `LOAD` segment alignment with `readelf -lW` against the largest target page size.
tags: [compatibility]
x-bp-when: native-binary
---

**What.** Before shipping an ARM binary, check its program headers with
`readelf -lW` and confirm every `LOAD` segment's `Align` is at least the
largest page size you target (`0x10000` covers 64 KiB). Pair this with the
allocator page-size check in [QPKG-009](QPKG-009--arm-page-size.md).

**Why.** A binary linked with 4 KiB segment alignment cannot be mapped on a
kernel with larger pages and fails at exec on those models only, so testing
on a 4 KiB-page board passes. It is a quick, static check that needs no
access to the target.

**How.**

```sh
# Verify on any ARM binary (Rust, C/C++, Go, or repackaged upstream)
readelf -lW arm_64/bin/myapp | awk '/LOAD/ {print $NF}'   # expect 0x10000

# Rust:
RUSTFLAGS="-C link-arg=-Wl,-z,max-page-size=65536" \
  cargo zigbuild --release --target aarch64-unknown-linux-musl

# C / C++:
LDFLAGS="-Wl,-z,max-page-size=65536" aarch64-linux-musl-gcc -static -O2 -o arm_64/bin/myapp main.c

# Go (internal linker already uses 64 KiB on linux/arm64; pass extldflags if cgo/external linking):
CGO_ENABLED=0 GOOS=linux GOARCH=arm64 go build -o arm_64/bin/myapp ./cmd/myapp
# with external linker: go build -ldflags '-linkmode=external -extldflags "-Wl,-z,max-page-size=65536"'
```

**When NOT to apply.** x86_64 binaries (`Align 0x1000` is correct there).
