---
type: Best-Practice Rule
title: Choose a native QPKG or a Container Station app on purpose
description: Choose a native QPKG or a Container Station app on purpose; a native package earns its cost only for host integration, small footprint, or a model with no container support.
tags: [packaging]
---

**What.** Before writing a QPKG, decide whether the app would be better as a
Container Station (Docker / `docker compose`) app. Build a native QPKG only
when it buys something a container cannot: tight integration with QTS (App
Center lifecycle, the QTS web proxy, Resource Monitor), a small RAM and disk
footprint, or a model where Container Station is unavailable.

**Why.** A native package owns problems a container image solves for you: a
static build per CPU architecture (QPKG-008), the boot-time root filesystem
reset (QPKG-015), upgrade-safe config (QPKG-022) and code-signing friction
(QPKG-034). An upstream that already publishes an official multi-arch image
gets upgrades with a tag change. Containers share the host kernel, so a
kernel page-size limit (QPKG-009) still applies inside them.

**How.** A container version for comparison:

```yaml
# docker-compose.yml in Container Station (QTS ships `docker compose`, v2)
services:
  app:
    image: example/app:1.4.2
    ports: ["9100:9000"]
    volumes: ["/share/AppData/app:/data"]
    restart: unless-stopped
```

Prefer the native QPKG when the app must start with the NAS before Container
Station, must appear in App Center, or must run on a model with too little
RAM for Container Station.

**When NOT to apply.** When the task is modifying an existing native vendor
package, the choice is already made; see QPKG-035 instead.
