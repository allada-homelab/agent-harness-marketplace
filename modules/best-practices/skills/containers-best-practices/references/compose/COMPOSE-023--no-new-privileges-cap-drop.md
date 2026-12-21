---
type: Best-Practice Rule
title: "Set `no-new-privileges` and `cap_drop: [ALL]` on production services"
description: "Set `security_opt: [\"no-new-privileges:true\"]` and `cap_drop: [ALL]` (adding back only needed caps) on production services; `no-new-privileges`, `=true` and `:true` are equivalent spellings."
tags: [least-privilege, permissions]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:15.026875Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:15.026875Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Engine 29.9.0; Compose 5.6.0"}
---

**What.** Add the `no-new-privileges` security option and drop every
Linux capability, adding back only what the process needs, on every
service that doesn't have a documented reason to skip them:

```yaml
services:
  api:
    security_opt:
      - "no-new-privileges:true"
    cap_drop: [ALL]
```

This sets the kernel's `PR_SET_NO_NEW_PRIVS` bit on the container's
processes, preventing any child process from acquiring elevated
privileges via `setuid` binaries, file capabilities, or
LSM-granted transitions.

**Why.** Without `no-new-privileges`, a process inside the container
that finds a `setuid` root binary on its filesystem can execute it and
gain root — even if the container was started as a non-root user
(DOCKER-005). The base images you build on contain a handful of
`setuid` binaries by default (`su`, `passwd`, `mount` on Debian; `su`,
`passwd` on Alpine). An attacker who lands code execution as the
unprivileged container user can bootstrap to UID 0 inside the
container, then look for kernel escape primitives.

`no-new-privileges` closes that path with zero functional cost for the
overwhelming majority of services — most containers never legitimately
need `setuid` transitions at runtime. It's also the foundation
Kubernetes' `securityContext.allowPrivilegeEscalation: false` relies
on; compose-level setups should match that posture.

Docker's default capability set is more than most apps use. Docker's
security docs: "The best practice for users would be to remove all
capabilities except those explicitly required for their processes."
With `cap_drop: [ALL]`, even a process running as root in the container
can't chown files, bind ports below 1024 or bypass file permissions. A
live check showed `chown` failing with `Operation not permitted` under
`--cap-drop ALL` and succeeding by default.

A useful mental model: this is the "lock the door even though you also
have an alarm" rule. DOCKER-005 (non-root user) is the alarm;
`no-new-privileges` is the deadbolt. The combination is much stronger
than either alone, because together they make in-container privilege
escalation require an actual kernel vulnerability rather than a
misconfiguration.

**How.**

```yaml
services:
  api:
    image: ghcr.io/myorg/myapp@sha256:...
    user: "10001:10001"           # DOCKER-005 — non-root
    security_opt:
      - "no-new-privileges:true"  # COMPOSE-023 — can't escalate even if setuid is reachable
    cap_drop:
      - ALL                        # COMPOSE-023 — drop every capability
    # cap_add: [NET_BIND_SERVICE]  # add back only what the process needs
    read_only: true                # related — read-only rootfs
    tmpfs:
      - /tmp
```

For a YAML anchor that propagates the safe defaults to every service:

```yaml
x-secure-defaults: &secure-defaults
  security_opt:
    - "no-new-privileges:true"
  cap_drop:
    - ALL

services:
  api:
    <<: *secure-defaults
    image: ghcr.io/myorg/myapp
    user: "10001:10001"
  worker:
    <<: *secure-defaults
    image: ghcr.io/myorg/myapp
    command: ["worker"]
    user: "10001:10001"
```

Note the syntax: `security_opt` is a list of strings. `no-new-privileges`,
`no-new-privileges=true` and `no-new-privileges:true` are equivalent;
all three set `NoNewPrivs: 1` in a live check. This file uses the colon
form as house style. Quote it so YAML doesn't read it as a key:value.
Reviewers and best-practices-audit must accept all three spellings.

Cite: [compose reference — security_opt](https://docs.docker.com/reference/compose-file/container-spec/#security_opt),
[compose reference — cap_drop](https://docs.docker.com/reference/compose-file/container-spec/#cap_drop),
[Docker security — kernel capabilities](https://docs.docker.com/engine/security/#linux-kernel-capabilities).

**When NOT to apply.** Three real cases:

1. **Services that genuinely need `setuid` transitions at runtime.** Rare — usually only true for containers running traditional Unix daemons that drop privileges via `setuid` (some legacy MTAs, certain sshd configurations). If you don't know whether your service needs it, it almost certainly doesn't.
2. **Dev containers that run `sudo` interactively.** A devcontainer where the human user invokes `sudo` from a shell needs privilege escalation to work. Omit `no-new-privileges` *only* for dev containers; never for production services.

3. **`cap_drop: [ALL]` on images whose entrypoint starts as root, then chowns or switches user.** Add back what the entrypoint needs; don't skip the drop. The official postgres image is the common case: `postgres:18-alpine` exited with `chown: /var/lib/postgresql/18/docker: Operation not permitted` under `cap_drop: [ALL]`, and started on a fresh volume with `cap_add: [CHOWN, SETUID, SETGID]`. Find the exact set by testing the image.

In every case, leave a comment in the compose file explaining the
exception so the next reviewer doesn't "fix" it back.
