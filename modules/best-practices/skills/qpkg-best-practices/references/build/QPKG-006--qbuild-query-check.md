---
type: Best-Practice Rule
title: Check the built package with `qbuild --query` before release
description: Check the built package with `qbuild --query` before release.
tags: [packaging, testing]
---

**What.** CI inspects each built `.qpkg` with `qbuild --query info`,
`--query dump` and `--query require`, and asserts the name, version and
requirements it expects.

**Why.** The values that matter are the ones in the built file's tail and
control archive, not the ones you meant to set in `qpkg.cfg`. A build-time
variable or a stale `build/` tree can ship the wrong version, which App Center
then treats as an upgrade or a downgrade (QDK guide §9).

**How.**

```sh
pkg=build/myapp_1.4.2_x86_64.qpkg
qbuild --query info "$pkg" | grep -q 'myapp' || exit 1
qbuild --query dump "$pkg" | grep -q '^QPKG_VER="1.4.2"' || exit 1
```

**When NOT to apply.** Only in CI. Never run `qbuild --query` or
`--extract` on a package you did not build yourself; see QPKG-036.
