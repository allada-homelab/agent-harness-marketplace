---
type: Best-Practice Rule
title: Ship statically linked (musl) binaries
description: Ship statically linked (musl) binaries; QTS glibc is old (2.21, some models 2.17).
tags: [compatibility, dependencies]
x-bp-when: native-binary
---

**What.** Native code in a QPKG is statically linked, typically against musl
(`x86_64-unknown-linux-musl`, `aarch64-unknown-linux-musl`). Do not link
against the NAS's glibc.

**Why.** QTS glibc is old and not upgraded with firmware: QTS 5.1.8 and 5.2.9
report glibc 2.21, and some models report 2.17
([QNAP community, 2026-10-31](https://community.qnap.com/t/upgrade-outdated-glibc-currently-2-21-in-upcoming-qts-5-2-x-releases/7399)).
Roon dropped QNAP support in 2026 for this reason. A binary built against a
current glibc fails to start with `GLIBC_2.xx not found`, which App Center
reports only as a failed start.

**How.**

```sh
cargo zigbuild --release --target aarch64-unknown-linux-musl
file target/aarch64-unknown-linux-musl/release/myapp   # expect "statically linked"
```

For a release you repackage, prefer the upstream `*-musl` artifact.

**When NOT to apply.** When the app needs a library that cannot be linked
statically, ship that library and its glibc in the package with a launcher
that sets the loader path. That is far more work, so treat it as a last
resort.
