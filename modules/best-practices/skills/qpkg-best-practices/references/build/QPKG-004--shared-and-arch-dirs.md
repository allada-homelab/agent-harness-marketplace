---
type: Best-Practice Rule
title: Put shared files in `shared/` and keep only the arch dirs you ship
description: Put shared files in `shared/`, only per-arch overrides in arch dirs, and keep only the arch dirs you really ship (`x86_64`, `arm_64`, `arm-x41`).
tags: [packaging]
---

**What.** Files the same on every architecture go in `shared/`. An
architecture directory (`x86_64`, `arm_64` for aarch64, `arm-x41` for Annapurna
AL-314 armv7) holds only that architecture's binaries and overrides. Delete
every architecture directory you do not build for.

**Why.** `qbuild` builds one package for each non-empty architecture
directory, and files there override `shared/`. A stray file in an unused
directory produces a package for a platform you never tested. The armv7
names are easy to confuse: in `qbuild`, `arm-x31` rejects `ARM_AL` (it is the
Mindspeed line) and `arm-x41` rejects `ARM_MS` (it is Annapurna AL-314). A
package built for the wrong one is refused at install with "Wrong
architecture". The QDK guide (§13) lists `arm-x19`, `arm-x31` and
`x86_ce53xx` as unsupported, although `qbuild` still accepts them.

**How.**

```text
myapp/
├── qpkg.cfg
├── package_routines
├── shared/        # myapp.sh service script, config templates, web assets
├── x86_64/        # bin/myapp built for x86_64
└── arm_64/        # bin/myapp built for aarch64
```

**When NOT to apply.** A pure-script package with no native code needs no
architecture directory: with none populated, `qbuild` makes one
architecture-less package from `shared/` (QDK guide §13).
