---
type: Best-Practice Rule
title: Verify repackaged upstream releases against published checksums
description: When repackaging an upstream release, verify it against the published checksums at build time.
tags: [supply-chain]
x-bp-when: native-binary
---

**What.** When a QPKG wraps an upstream release binary instead of building
it, the build downloads the exact version and verifies it against the
upstream checksum file before packaging. Pin the version in the build.

**Why.** A QPKG runs as root on the NAS (QPKG-012). A binary swapped on a
mirror or changed by a re-tagged release ends up in every user's NAS under
your package name. Pinning also keeps `QPKG_VER` and the shipped binary in
step.

**How.**

```sh
v=1.0.4
curl -fLO "https://github.com/example/app/releases/download/v$v/app-linux-aarch64-musl-v$v.zip"
curl -fLO "https://github.com/example/app/releases/download/v$v/SHA256SUMS"
sha256sum -c --ignore-missing SHA256SUMS
```

**When NOT to apply.** When you build the binary yourself from a pinned
source revision, the checksum step moves to the source download.
