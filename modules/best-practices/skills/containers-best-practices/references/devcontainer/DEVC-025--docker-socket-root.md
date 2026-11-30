---
type: Best-Practice Rule
title: A Docker socket in the container is root on the host — make it an explicit choice
description: A Docker socket (docker-outside-of-docker) is root on the host — every credential boundary is moot with it, especially with auto-approve agents; make it an explicit, documented choice.
tags: [least-privilege, permissions]
x-bp-when: devcontainer
---

**What.** Mounting the host's Docker socket — directly or through the
`docker-outside-of-docker` feature, which binds `/var/run/docker.sock` to
`/var/run/docker-host.sock` — gives every process in the container
root-equivalent control of the host when the daemon is rootful. Treat it
as a documented, accepted risk, or don't mount it.

**Why.** Docker's own docs: "The `docker` group grants root-level
privileges to the user." Through the socket any process can run
`docker run --rm -v /:/host …` and read or write any host file, including
the SSH keys and tokens you carefully kept out of the container
(DEVC-006, DEVC-019). A coding agent in an auto-approve / bypass-
permissions mode runs arbitrary commands without review. With the socket
present, every other credential boundary in the config is moot: the
agent is one command away from host root. DooD is not "scoped to
Docker": for a rootful daemon, Docker access *is* host root.

**How.**

1. Don't add the socket by default. Most dev loops need it only for
   `docker build` or testcontainers.
2. When needed, prefer a boundary that isn't host root:
   - a **rootless** Docker daemon on the host (the socket then maps to an
     unprivileged host user),
   - a **remote builder** (`docker buildx create --driver remote`, a CI
     builder, or a VM) for image builds,
   - Docker-in-Docker (`docker-in-docker` feature) when isolation matters
     more than speed. It needs `privileged`, so it isolates the *host
     daemon* but not the kernel.
3. If you keep DooD on a rootful daemon, say so where contributors will
   see it:

```jsonc
{
  "features": {
    // ACCEPTED RISK: host Docker socket = root on the host. Any process in this
    // container (including agents in bypass mode) can `docker run -v /:/host`.
    "ghcr.io/devcontainers/features/docker-outside-of-docker:1": { "moby": false }
  }
}
```

Cite: [Docker — manage Docker as a non-root user](https://docs.docker.com/engine/install/linux-postinstall/),
[docker-outside-of-docker mounts](https://github.com/devcontainers/features/blob/47406487f9b4965e4f9865f20b86805b1e2d5c0f/src/docker-outside-of-docker/devcontainer-feature.json#L67-L73),
[Docker — rootless mode](https://docs.docker.com/engine/security/rootless/).

**When NOT to apply.** Single-user machines where the container user is
already trusted with host root (it's your laptop, you're in the `docker`
group anyway) and no autonomous agent runs inside. Even then, write the
comment: the next contributor or agent config may not share that
assumption.
