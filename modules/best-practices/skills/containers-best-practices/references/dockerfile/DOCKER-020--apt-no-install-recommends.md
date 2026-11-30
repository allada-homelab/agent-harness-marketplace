---
type: Best-Practice Rule
title: "`apt-get install` needs `--no-install-recommends`"
description: Pass `--no-install-recommends` to `apt-get install` (and the RHEL `--setopt=install_weak_deps=False` equivalent) — recommends pull in tens of MB of unneeded packages.
tags: [image-size, dependencies]
x-bp-when: dockerfile
---

**What.** Always pass `--no-install-recommends` to `apt-get install`
(and the matching `dnf install --setopt=install_weak_deps=False` on
RHEL-family). Without it, apt pulls in every package's "Recommends:"
list — which historically includes documentation, man pages, GUI
helpers, and surprisingly heavy adjacent packages.

**Why.** Two costs:

1. **Image bloat.** Common case: installing `git` without `--no-install-recommends` pulls in `perl`, `liberror-perl`, `git-man`, `less`, `patch`, plus dependencies — adding ~40MB to a slim image for things the container will never use. Multiplied across several `apt-get install` lines, this is hundreds of MB.
2. **Attack surface.** Every installed binary is a potential CVE target. Recommends frequently pulls in network tools, debugging utilities, and language runtimes (perl, python2) that have nothing to do with the package you actually wanted.

The default behavior here is a hangover from desktop Debian/Ubuntu,
where pulling in recommends is conventionally helpful. In a container,
it's almost always wrong.

**How.**

```dockerfile
# bad — pulls in recommends
RUN apt-get update && apt-get install -y curl git

# good
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl git ca-certificates \
 && rm -rf /var/lib/apt/lists/*
```

If a *specific* recommended package is actually needed, name it
explicitly alongside the main package — this keeps the intent
auditable:

```dockerfile
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      git \
      git-lfs \
      less \
 && rm -rf /var/lib/apt/lists/*
```

For RHEL families (UBI, Rocky, Alma, Fedora):

```dockerfile
RUN dnf install -y --setopt=install_weak_deps=False --setopt=tsflags=nodocs \
      curl git \
 && dnf clean all
```

(`tsflags=nodocs` skips documentation, the RHEL analogue of
recommends bloat.)

**When NOT to apply.** Dev container *base* images that are
intentionally batteries-included for human use — but even then, prefer
to name the convenience packages explicitly rather than relying on
recommends. Production / runtime images should always use the flag.
