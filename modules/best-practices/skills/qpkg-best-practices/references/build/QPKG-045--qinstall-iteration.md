---
type: Best-Practice Rule
title: Iterate on `package_routines` by rerunning `qinstall.sh` on a test NAS
description: Iterate on `package_routines` by rerunning `sh qinstall.sh` from an extracted build on a test NAS.
tags: [testing, dev-environment]
---

**What.** While developing install hooks, extract a built package on a test
NAS, edit `package_routines` there, and rerun `sh qinstall.sh` from that
directory instead of rebuilding for each change. Copy the final hooks back to
the source tree and rebuild before release.

**Why.** Each rebuild recompresses the whole data archive and reassembles the
package, which is slow for large payloads (Cookbook, "Faster build process
during development"). `qinstall.sh` reads `qpkg.cfg`, `package_routines` and
`./data.tar.gz` from the current directory (`shared/scripts/qinstall.sh`),
so the extracted directory is a complete installer.

**How.**

```sh
# on a test NAS, as admin, with a package you built
qbuild --extract myapp_1.4.2_x86_64.qpkg /share/dev/myapp-x
cd /share/dev/myapp-x
vi package_routines
sh qinstall.sh
```

**When NOT to apply.** Never on a NAS with data you care about: this is a
real install or upgrade, run as root. Never on a package you did not build
(QPKG-036).
