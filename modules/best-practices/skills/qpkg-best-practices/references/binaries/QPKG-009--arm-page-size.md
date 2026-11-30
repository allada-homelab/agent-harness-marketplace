---
type: Best-Practice Rule
title: Treat kernel page size as a build input on ARM
description: "Treat kernel page size as a build input on ARM: `getconf PAGESIZE` on the target, and no allocator built for 4 KiB pages."
tags: [compatibility, memory]
x-bp-when: native-binary
---

**What.** Before building for an ARM QNAP, find its kernel page size with
`getconf PAGESIZE` on the target. Do not ship an allocator built for 4 KiB
pages to a kernel with larger ones. Prefer an allocator that reads the page
size at runtime (musl's, mimalloc). If you must use jemalloc, build it with
`JEMALLOC_SYS_WITH_LG_PAGE=16` (64 KiB), which is valid on every smaller page
size. Pair this allocator check with ELF segment alignment
([QPKG-010](QPKG-010--arm-elf-load-alignment.md)).

**Why.** Annapurna AL-314 QNAPs report a 32 KiB page size. Alpine 3.18+ musl
builds segfaulted there
([home-assistant/core#86589](https://github.com/home-assistant/core/issues/86589)).
jemalloc built for 4 KiB pages aborts with
`<jemalloc>: Unsupported system page size` on AL-324 and TS-531P models
([qdrant/qdrant#2474](https://github.com/qdrant/qdrant/issues/2474), 2023).
tikv-jemalloc-sys documents that the configured page size "must be at least
as large as the system page size"
([tikv/jemallocator](https://github.com/tikv/jemallocator/blob/main/jemalloc-sys/README.md)).

**How.**

```sh
ssh admin@nas getconf PAGESIZE      # e.g. 32768 on AL-314
JEMALLOC_SYS_WITH_LG_PAGE=16 cargo zigbuild --release --target aarch64-unknown-linux-musl
```

**When NOT to apply.** x86_64 QNAPs use 4 KiB pages; the rule is about ARM
models.
