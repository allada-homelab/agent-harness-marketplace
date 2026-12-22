---
type: Best-Practice Rule
title: Treat kernel page size as a build input on ARM
description: "Treat kernel page size as a build input on ARM: `getconf PAGESIZE` on the target, and no allocator built for 4 KiB pages."
tags: [compatibility, memory]
x-bp-when: native-binary
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:00.560428Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:00.560428Z", x-bp-against: "tikv/jemallocator main README, HA core #86589, qdrant #2474"}
sources:
  - {id: "jemalloc-sys-readme", resource: "https://github.com/tikv/jemallocator/blob/main/jemalloc-sys/README.md"}
  - {id: "ha-core-86589", resource: "https://github.com/home-assistant/core/issues/86589"}
  - {id: "qdrant-2474", resource: "https://github.com/qdrant/qdrant/issues/2474"}
---

**What.** Before building for an ARM QNAP, find its kernel page size with
`getconf PAGESIZE` on the target. Do not ship an allocator built for 4 KiB
pages to a kernel with larger ones. Prefer an allocator that reads the page
size at runtime (musl's, mimalloc). If you must use jemalloc, build it with
`JEMALLOC_SYS_WITH_LG_PAGE=16` (64 KiB), which is valid on every smaller page
size. Pair this allocator check with ELF segment alignment
([QPKG-010](QPKG-010--arm-elf-load-alignment.md)).

**Why.** On Annapurna AL-314 QNAPs (32-bit ARMv7 Cortex-A15) the strace in a report shows
32768-byte mappings, and Alpine musl builds segfaulted there
([home-assistant/core#86589](https://github.com/home-assistant/core/issues/86589)).
jemalloc built for 4 KiB pages aborts with
`<jemalloc>: Unsupported system page size` on an AL-324 QNAP (64-bit ARM)
([qdrant/qdrant#2474](https://github.com/qdrant/qdrant/issues/2474), 2023).
tikv-jemalloc-sys documents that the configured page size "must be at least
as large as the system page size"
([tikv/jemallocator](https://github.com/tikv/jemallocator/blob/main/jemalloc-sys/README.md)).

**How.**

```sh
ssh admin@nas getconf PAGESIZE      # read it on your model; don't assume
# 64-bit ARM models (e.g. AL-324); 32-bit AL-314 needs armv7-unknown-linux-musleabihf
JEMALLOC_SYS_WITH_LG_PAGE=16 cargo zigbuild --release --target aarch64-unknown-linux-musl
```

**When NOT to apply.** x86_64 QNAPs use 4 KiB pages; the rule is about ARM
models.
