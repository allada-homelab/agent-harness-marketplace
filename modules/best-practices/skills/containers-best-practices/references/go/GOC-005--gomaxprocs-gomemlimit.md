---
type: Best-Practice Rule
title: Rely on Go 1.25+ container-aware `GOMAXPROCS` and set `GOMEMLIMIT` at deploy time
description: On Go ≥ 1.25, rely on native container-aware `GOMAXPROCS` (do not set `GOMAXPROCS`; drop `automaxprocs`) and set `GOMEMLIMIT` at deploy time (~70–80% of container memory limit).
tags: [resource-limits, performance, memory]
x-bp-when: go
x-bp-requires: go>=1.25
generated: {by: "process:rules-sweep", at: "2026-12-21T14:55:30.917627Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:55:17.238957Z", x-bp-against: "golang-docs@f7d4ef51950e; golang:1.26-trixie on Docker Engine 29.9.0, buildx v0.38.0, Compose v5.6.0"}
  - {by: "process:rules-sweep", at: "2026-12-21T14:55:30.917627Z", x-bp-against: "golang-docs@f7d4ef51950e; golang:1.26-trixie on Docker Engine 29.9.0, buildx v0.38.0, Compose v5.6.0"}
---

**What.** On Go ≥ 1.25, do **not** set `GOMAXPROCS` (an env var in a
Dockerfile, Compose file or manifest) or call `runtime.GOMAXPROCS(n)` at
startup; either disables both the cgroup-limit default and the periodic
update. Remove `go.uber.org/automaxprocs`. Pair container memory limits with
`GOMEMLIMIT` configured at **deploy time** (Compose/Kubernetes, ~70–80% of the
container's memory limit), not baked into the Dockerfile.

**Why.** Go 1.25 defaults `GOMAXPROCS` to the cgroup CPU bandwidth limit when it
is lower than the logical CPU count, and periodically updates it when that
limit or the CPU count changes:

Source: https://github.com/golang/website/blob/f7d4ef51950e60c0bc25ec53707c7f1c60ebec88/_content/doc/go1.25.md#L104-L118

> 1. On Linux, the runtime considers the CPU bandwidth limit of the cgroup
>    containing the process, if any. If the CPU bandwidth limit is lower than the
>    number of logical CPUs available, `GOMAXPROCS` will default to the lower
>    limit. In container runtime systems like Kubernetes, cgroup CPU bandwidth
>    limits generally correspond to the "CPU limit" option. The Go runtime does
>    not consider the "CPU requests" option.
>
> 2. On all OSes, the runtime periodically updates `GOMAXPROCS` if the number
>    of logical CPUs available or the cgroup CPU bandwidth limit change.
>
> Both of these behaviors are automatically disabled if `GOMAXPROCS` is set
> manually via the `GOMAXPROCS` environment variable or a call to
> …`runtime.GOMAXPROCS`… They can also be disabled explicitly with the …
> `containermaxprocs=0` and `updatemaxprocs=0`,
> respectively.

The limit is the cgroup CPU bandwidth limit (Kubernetes `resources.limits.cpu`,
Compose `cpus` / `deploy.resources.limits.cpus`), not CPU requests or shares: a
workload with only a CPU request gets `GOMAXPROCS` = the node's CPUs.
`GODEBUG=containermaxprocs=0` drops the cgroup default;
`GODEBUG=updatemaxprocs=0` keeps the startup default and turns the periodic
update off. The behavior follows the main module's `go.mod` `go` line (≥ 1.25),
not the toolchain version. Observed on Docker Engine 29.9.0 with a Go 1.26
toolchain on a 12-CPU host: `--cpus=1` → 2, `--cpus=2.5` → 3,
`--cpu-shares=256` → 12, `--cpus=1 -e GOMAXPROCS=4` → 4,
`GODEBUG=containermaxprocs=0` → 12, and a `go 1.24` `go.mod` with `--cpus=1` →
12, so the value is rounded up from the limit (with a floor of 2 here), not
equal to it. Conversely,
Go does **not** auto-derive `GOMEMLIMIT` from cgroups: without it, the GC sizes
heap growth against host RAM and can trigger sudden kernel `OOMKilled` crashes.

**How.**

```yaml
# compose.yml / Kubernetes manifest (deploy time, not Dockerfile)
services:
  api:
    image: ghcr.io/org/api@sha256:...
    deploy:
      resources:
        limits:
          cpus: "2.0"
          memory: 512M
    environment:
      # GOMAXPROCS intentionally omitted — Go 1.25+ tracks cgroups dynamically
      GOMEMLIMIT: 400MiB
```

Cite: [Go 1.25 release notes — Container-aware GOMAXPROCS](https://go.dev/doc/go1.25).

**When NOT to apply.** Codebases stuck on Go < 1.25 still need `automaxprocs`
or deploy-time `GOMAXPROCS` until upgraded.
