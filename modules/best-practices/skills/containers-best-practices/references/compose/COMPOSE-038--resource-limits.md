---
type: Best-Practice Rule
title: Set memory, CPU and pids limits on long-lived services on shared hosts
description: Set `deploy.resources.limits` (memory, cpus, pids) on long-lived services on shared hosts — plain Compose applies them; one source per limit; rootless needs cgroup v2 + systemd.
tags: [resource-limits, memory]
x-bp-when: compose
---

**What.** Give long-lived services on a shared host resource limits under
`deploy.resources.limits` (`memory`, `cpus`, `pids`). Use one source per
limit: either the `deploy` block or the service-level
`mem_limit` / `cpus` / `pids_limit`, not both.

**Why.** Without a limit, one leaking or fork-bombing container can
starve the whole host. Plain Compose applies these limits to standalone
containers, not only under Swarm. Checked on Compose v5.6.0:
`memory: 64M`, `cpus: "0.5"` and `pids: 50` set `Memory=67108864`,
`NanoCpus=500000000` and `PidsLimit=50`, and a 32M memory reservation
set `MemoryReservation`. The reference requires `mem_limit` to match
`limits.memory` when both are set, which is why one source is enough.
On rootless Docker, cgroup limits work only with cgroup v2 and systemd.
Check `docker info` for `Cgroup Driver` and `Cgroup Version`; a
`Cgroup Driver` of `none` means the limits are not enforced.

**How.**

```yaml
services:
  worker:
    build: .
    deploy:
      resources:
        limits:
          memory: 512M
          cpus: "1.0"
          pids: 256
        reservations:
          memory: 256M
```

Cite: [compose deploy — resources](https://docs.docker.com/reference/compose-file/deploy/#resources),
[compose reference — mem_limit](https://docs.docker.com/reference/compose-file/services/#mem_limit),
[rootless mode tips — limiting resources](https://docs.docker.com/engine/security/rootless/tips/).

**When NOT to apply.** A single-tenant dev machine running one stack;
there, limits mostly cause confusing OOM kills. Set them from measured
usage, not guesses.
