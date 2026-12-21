---
type: Best-Practice Rule
title: "Set `\"init\": true` at the devcontainer.json level for proper PID 1"
description: "Set `\"init\": true` at the devcontainer.json level (it also reaches Compose configs; `services.<x>.init: true` is an alternative) so signals + zombie reaping work — not `runArgs --init`, which Compose configs silently ignore; same DOCKER-006 rationale, at the dev-container layer."
tags: [signals, graceful-shutdown]
x-bp-when: devcontainer
generated: {by: "process:rules-sweep", at: "2026-12-21T14:06:15.738149Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:06:15.738149Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Engine 29.9.0; Compose 5.6.0"}
---

**What.** The dev container spec supports a top-level `"init": true`
field that adds `--init` to the container's run args. Use it instead of
relying on the image's entrypoint to handle signals correctly, and
instead of `"runArgs": ["--init"]`, which is silently ignored under a
Docker Compose config (DEVC-016, DEVC-017).

**Why.** Same rationale as DOCKER-006 (PID 1 / signal handling) applied
to dev containers: most editors and language servers fork child
processes; without proper init, those zombies accumulate over the
lifetime of the dev container. After a week of editing, your dev
container's process table is filled with `<defunct>` python / node /
gopls workers. Stop becomes slow because the daemon waits for a
proper SIGTERM response that never comes.

**How.**

```jsonc
{
  "image": "mcr.microsoft.com/devcontainers/python:3-3.12-trixie",
  "init": true                              // adds --init to docker run
}
```

The same property works in `dockerComposeFile` mode: the CLI writes it
into its generated compose override. Checked with CLI 0.89.0 on a
compose config: `"init": true` gave the container `HostConfig.Init=true`,
while `"runArgs": ["--init"]` left it unset (`<nil>`) with no warning.
Setting `init: true` on the service in the compose file is an
alternative, not a requirement:

```yaml
services:
  dev:
    image: myimage
    init: true
```

Cite: [containers.dev — init](https://containers.dev/implementors/json_reference/),
[spec — `init`](https://github.com/devcontainers/spec/blob/c95ffeed1d059abfe9ffbe79762dc2fa4e7c2421/docs/specs/devcontainerjson-reference.md?plain=1#L23),
[compose reference — services.init](https://docs.docker.com/reference/compose-file/container-spec/#init).

**When NOT to apply.** When the image's entrypoint already runs a real
init process (`tini`, `dumb-init`, `s6-overlay`) and you've verified it
works. Setting `init: true` on top is harmless but redundant.
