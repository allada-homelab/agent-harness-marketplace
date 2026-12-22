---
type: Best-Practice Rule
title: Don't give general services `use_api_socket`
description: "Don't set `use_api_socket: true` on application services: it mounts the engine API socket and your registry credentials, so a compromise reaches host root and registry push; reserve it for tooling containers that drive Docker."
tags: [least-privilege, secrets]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:08:31.724651Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:31.724651Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Compose v5.6.0, buildx v0.38.0"}
---

**What.** Don't set `use_api_socket: true` on general application
services. Reserve it for tooling containers whose job is to drive Docker,
and comment each use as an accepted risk.

**Why.** The container gets the engine's API socket, and "your credentials
are mounted inside the container", so it can pull and push to your
registries as you. On a rootful daemon, engine API access is root on the
host (DEVC-025 covers the same exposure for dev containers). A
compromised app then means host root plus theft of registry credentials.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/reference/compose-file/container-spec.md

> When `use_api_socket` is set, the container is able to interact with the underlying container engine through the API socket.
> Your credentials are mounted inside the container so the container acts as a pure delegate for your commands relating to the container engine.

Observed on Docker Engine 29.9.0 / Compose v5.6.0: `docker compose create`
for a service with `use_api_socket: true` produced a read-write bind of
`/var/run/docker.sock` and `DOCKER_CONFIG=/run/secrets/docker` (inspected
without starting the container).

**How.** Find uses with `git grep -n use_api_socket -- '*compose*.y*ml'`,
remove them from application services, and prefer a remote builder or a
rootless daemon (SEC-024) for services that need to build or run images.

```yaml
services:
  api:
    build: .                 # no use_api_socket
  ci-runner:
    image: registry.example/ci-runner:1.4.0
    use_api_socket: true     # accepted risk: this container drives docker on our behalf
```

**When NOT to apply.** A container whose purpose is to run `docker`
commands on your behalf, on a host where it is already trusted with that.
