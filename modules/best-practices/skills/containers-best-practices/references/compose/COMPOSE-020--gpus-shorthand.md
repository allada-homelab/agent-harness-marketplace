---
type: Best-Practice Rule
title: Use the `gpus:` shorthand for GPU services
description: Use the `gpus:` shorthand (Compose ≥2.30) for GPU services; on shared hosts set `count` or `device_ids` (never both — unset reserves every GPU), and give the longhand `capabilities`.
tags: [gpu, resource-limits]
x-bp-when: compose
---

**What.** Compose ≥2.30 ships a top-level `gpus:` field on a service
that replaces the older `deploy.resources.reservations.devices` GPU
declaration. The new form is one line:

```yaml
services:
  trainer:
    image: nvidia/cuda:12.3.2-base-ubuntu22.04
    gpus: all                              # all available GPUs
    command: ["nvidia-smi"]
```

Or scoped:

```yaml
services:
  inference:
    image: myorg/inference:latest
    gpus:
      - driver: nvidia
        count: 1                          # one GPU
        capabilities: [gpu, compute]
```

**Why.** The old way — through `deploy.resources` — works, but it's
verbose, Swarm-flavored, and most operators don't remember the exact
schema. Compare:

```yaml
# old — pre-2.30
services:
  trainer:
    image: nvidia/cuda:12.3.2-base-ubuntu22.04
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: all
              capabilities: [gpu]
```

```yaml
# new — Compose ≥2.30
services:
  trainer:
    image: nvidia/cuda:12.3.2-base-ubuntu22.04
    gpus: all
```

The old form lives under `deploy.resources`, which reads as
Swarm-only but is applied by plain Compose too. A live check on Compose
v5.6.0 showed memory limits and reservations set on a standalone
container. `gpus:` is simply the shorter spelling, and it implies the
`gpu` capability.

The [Compose file reference](https://docs.docker.com/reference/compose-file/services/#gpus)
documents `gpus:` ("Requires: Docker Compose 2.30.0 and later") as
"equivalent to a device request with an implicit gpu capability". The
[GPU support how-to](https://docs.docker.com/compose/how-tos/gpu-support/)
still shows only the `deploy.resources.reservations.devices` longhand,
which keeps working.

**How.** Common patterns:

```yaml
# All visible GPUs (typical for single-host single-tenant workloads)
services:
  trainer:
    gpus: all

# Specific count
services:
  inference:
    gpus:
      - count: 2

# Specific device IDs (multi-tenant host where you partition GPUs)
services:
  worker-0:
    gpus:
      - device_ids: ["0"]
  worker-1:
    gpus:
      - device_ids: ["1"]

# Driver + capabilities (rare — only when you need non-default driver or capability set)
services:
  cuda-compute-only:
    gpus:
      - driver: nvidia
        count: 1
        capabilities: [compute, utility]    # skip the `graphics` capability
```

**Scope the reservation on shared hosts.** An unset `count` (or
`count: all`) reserves every matching GPU on the host. On a multi-GPU
host shared between services, set either `count:` or `device_ids:`,
never both: Compose rejects the pair with `"count" and "device_ids"
attributes are exclusive` (rc=1, in both `gpus:` and the longhand). The
longhand must also list `capabilities`, or config fails with
`devices.0 missing property 'capabilities'`.

Cite: [Compose GPU support](https://docs.docker.com/compose/how-tos/gpu-support/),
[compose-file/gpus](https://docs.docker.com/reference/compose-file/services/#gpus),
[compose deploy — devices](https://docs.docker.com/reference/compose-file/deploy/#devices).

The container still needs the NVIDIA Container Toolkit installed on
the host (`nvidia-container-runtime` / `nvidia-ctk`) — Compose only
*declares* the GPU need; the runtime does the actual mount. If
`docker compose up` reports "could not select device driver 'nvidia'",
the host toolkit isn't installed, not a compose issue.

**When NOT to apply.**

- Compose <2.30 — the `gpus:` field is unknown. Stay on the `deploy.resources.reservations.devices` longhand until you can bump Compose.
- Files also deployed with `docker stack deploy` — Swarm reads `deploy.resources`, so keep the longhand there.
- Non-NVIDIA GPUs (AMD ROCm, Intel) — the `driver:` field accepts other strings, but the ecosystem support is thinner. Verify your runtime supports the driver string before relying on the shorthand.
