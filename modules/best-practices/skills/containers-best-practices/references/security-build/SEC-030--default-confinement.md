---
type: Best-Practice Rule
title: Don't strip default confinement from containers (`privileged`, `seccomp=unconfined`, `apparmor=unconfined`, `label=disable`)
description: "Don't strip default confinement from containers: no `privileged: true`, `seccomp=unconfined`, `apparmor=unconfined` or `label=disable` on compose services or `docker run` (dev containers: DEVC-017)."
tags: [least-privilege, permissions]
---

**What.** On compose services, `docker run` scripts and deploy configs,
don't set `privileged: true` / `--privileged`, or `security_opt` /
`--security-opt` values `seccomp=unconfined`, `apparmor=unconfined` or
`label=disable`. Treat a hand-written seccomp profile that replaces the
default as a finding to review, too.

**Why.** Docker's defaults are what keep many kernel bugs out of reach:
its list of vulnerabilities that never affected containers "assumes
containers are run without adding extra capabilities or not run as
`--privileged`". On seccomp the docs are direct: it "is instrumental
for running Docker containers with least privilege. It is not
recommended to change the default `seccomp` profile." Each of these
options removes one layer, and `privileged` removes most of them at
once; on a rootful daemon (SEC-024) the result is close to host root.
Checked live: `grep Seccomp: /proc/self/status` printed `Seccomp: 2`
(filter active) by default and `Seccomp: 0` with
`--security-opt seccomp=unconfined`.

**How.**

```yaml
# bad
services:
  worker:
    image: ghcr.io/org/worker@sha256:...
    privileged: true
    security_opt:
      - seccomp=unconfined
      - apparmor=unconfined
```

```yaml
# good — keep the defaults; add back only the one capability needed
services:
  worker:
    image: ghcr.io/org/worker@sha256:...
    cap_drop: [ALL]
    cap_add: [NET_BIND_SERVICE]
    security_opt:
      - no-new-privileges:true
```

If a tool needs one blocked syscall, start from Docker's default profile
and allow that syscall, rather than running unconfined. COMPOSE-023
covers the rest of the service hardening.

Cite: [seccomp security profiles](https://docs.docker.com/engine/security/seccomp/),
[security non-events](https://docs.docker.com/engine/security/non-events/).

**When NOT to apply.** Dev containers are governed by DEVC-017, which
covers debugger exceptions. Workloads that genuinely need it (Docker-in-
Docker, system containers, hardware access) belong on an isolated host
(SEC-024), with the reason written next to the option.
