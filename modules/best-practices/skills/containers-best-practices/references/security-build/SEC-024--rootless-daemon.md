---
type: Best-Practice Rule
title: Run the daemon rootless (or with userns-remap) on hosts that run untrusted workloads
description: Run the daemon rootless (or with userns-remap, enabled on a fresh install — it hides existing objects and blocks `--privileged` / host namespaces without `--userns=host`) on hosts that run untrusted workloads; neither replaces DOCKER-005.
tags: [least-privilege, permissions]
x-bp-when: docker-host
---

**What.** On a host that runs containers you don't fully trust — CI
runners for outside contributors, multi-tenant build hosts, anything
executing third-party images or agent-generated code — run Docker in
[rootless mode](https://docs.docker.com/engine/security/rootless/), or
at least enable [user-namespace remapping](https://docs.docker.com/engine/security/userns-remap/)
(`"userns-remap": "default"` in `daemon.json`).

**Why.** By default a container's root is the host's root, held back
only by capabilities, seccomp and namespaces; a container-escape bug or a
misconfiguration (a privileged flag, a sensitive bind mount) turns into
host root. Rootless mode runs the daemon and containers "as a non-root
user to mitigate potential vulnerabilities in the daemon and the
container runtime." With userns-remap, container root maps to an
unprivileged high UID, so an escaped process "is running as an
unprivileged high-number UID on the host, which does not even map to a
real user."

**How.**

```bash
# rootless: per-user daemon, no root required after install
dockerd-rootless-setuptool.sh install
export DOCKER_HOST=unix://$XDG_RUNTIME_DIR/docker.sock
```

Or keep the rootful daemon and remap container root — in
`/etc/docker/daemon.json`:

```json
{ "userns-remap": "default" }
```

Enable `userns-remap` on a new installation. Turning it on hides the
existing images and containers, because Docker keeps remapped objects in
a subdirectory of `/var/lib/docker/`, and turning it off hides everything
created while it was on. Under remapping, `--pid=host`, `--network=host`
and `--privileged` are incompatible unless that container opts out with
`--userns=host`, so compose files and dev containers that rely on them
break
([userns-remap — prerequisites](https://docs.docker.com/engine/security/userns-remap/#prerequisites),
[known limitations](https://docs.docker.com/engine/security/userns-remap/#user-namespace-known-limitations)).

Neither replaces DOCKER-005: the image should still run as a non-root
user, so that an app compromise doesn't even get container root.

**When NOT to apply.** Hosts that only run your own trusted images, where
the rootless limitations (no privileged ports below 1024 without setup,
some storage drivers and `--net=host` behaviors differ, bind-mounted
files owned by remapped UIDs) cost more than they protect. Dev
containers and tools that assume the rootful daemon's socket and UID
mapping break under a rootless daemon — keep those on the default
daemon deliberately rather than by accident.
