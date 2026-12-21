---
type: Best-Practice Rule
title: Run as a non-root user in the final stage
description: Run as a non-root user in the final stage, with an explicit `USER <uid>:<gid>`; a user with no primary group runs with the root group.
tags: [least-privilege, permissions]
x-bp-when: dockerfile
generated: {by: "process:rules-sweep", at: "2026-12-21T14:54:14.506564Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:54:14.506564Z", x-bp-against: "docker-node@b88a487 distroless@6e0856f bun@00feebc; Docker Engine 29.9.0, Buildx v0.38.0, Compose v5.6.0"}
---

**What.** The final stage must end with a `USER` directive that points at a
non-root account. Use a numeric UID and GID (e.g. `USER 10001:10001`) for
compatibility with Kubernetes `runAsNonRoot` policies.

**Why.** A container that runs as root and is then compromised gives the
attacker root inside the container — and on misconfigured hosts, that's a
small step from root on the host (especially with kernel exploits or mounted
sockets). Modern orchestration (Kubernetes, OpenShift, Nomad) increasingly
refuses to run root containers by default.

**How.**

```dockerfile
# create a real user (so /etc/passwd entry exists for libraries that need it)
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app

USER 10001:10001
WORKDIR /app
ENTRYPOINT ["/app/entrypoint"]
```

Name the group too. The Dockerfile reference warns: "When the user doesn't
have a primary group then the image (or the next instructions) will be run
with the `root` group"
([USER](https://docs.docker.com/reference/dockerfile/#user)). A bare
`USER 10001` with no `/etc/passwd` entry gets exactly that: `docker run`
on such an image prints `uid=10001 gid=0(root) groups=0(root)`, so every
file the process creates is root-group owned. Copied files are `0:0`
unless the `COPY` passes `--chown`.

For distroless: use the `:nonroot` variant (`gcr.io/distroless/cc-debian13:nonroot`),
which ships with UID 65532 already configured. The distroless README lists only
`-debian13` images as published and updated and calls any other tag deprecated
and no longer updated, so a `-debian12` tag still pulls but gets no rebuilds.

For the official `node` and `oven/bun` images, do not add a second account: they
already ship an unprivileged user (`node` / `bun`, uid and gid 1000). Write it
numerically, `USER 1000:1000`, so a `runAsNonRoot` check can verify it.

Source: https://github.com/nodejs/docker-node/blob/b88a487c8c7dc48b1990f1321fec1b15074b6387/docs/BestPractices.md#L72-L80

> The node images provide the `node` user with uid 1000 for such purpose.

Source: https://github.com/oven-sh/bun/blob/00feebc7061abdae77a031a121d8e2faaf31297a/docs/guides/ecosystem/docker.mdx#L46-L55

> USER bun

Source: https://github.com/GoogleContainerTools/distroless/blob/6e0856fa61503fea861c0dbd87278c1ccca3a51e/README.md#L26-L49

> Any other tags are considered deprecated and are no longer updated

Observed on Docker Engine 29.9.0: `id` in `node:24-slim` prints
`uid=1000(node) gid=1000(node)`, in `oven/bun:1-slim` `uid=1000(bun) gid=1000(bun)`,
and `gcr.io/distroless/cc-debian13:nonroot` has `User` 65532 on every published
architecture.

Watch for files that need to be readable/writable by the non-root user —
`chown` them in the build stage before the `USER` switch.

**When NOT to apply.** When the workload genuinely needs root (kernel
modules, system-level debugging containers). Document *why*.

A port below 1024 is not such a reason on a bridge network. Current Engine
sets `net.ipv4.ip_unprivileged_port_start=0` in the container's network
namespace, so a non-root `USER` binds port 80 with no capability. Observed
on Engine 29.9.0: `docker run --user 65534 alpine` reads `0` from
`/proc/sys/net/ipv4/ip_unprivileged_port_start` and `nc -l -p 80` listens.
`--cap-add NET_BIND_SERVICE` does not help a non-root process: its
effective set stays empty (`CapEff: 0000000000000000`) unless the binary
carries file capabilities. The exception is `network_mode: host`
(`--network host`), where the host's floor of 1024 applies and the bind
fails with `Permission denied`. There, grant the binary
`cap_net_bind_service` as a file capability
([Linux kernel capabilities](https://docs.docker.com/engine/security/#linux-kernel-capabilities))
rather than run as root.
