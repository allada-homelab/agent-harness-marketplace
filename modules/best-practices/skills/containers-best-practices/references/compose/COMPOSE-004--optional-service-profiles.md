---
type: Best-Practice Rule
title: Gate optional services with `profiles`
description: "Gate optional services with `profiles` (tools, debug, monitoring); a dependency in an inactive profile is an error, not auto-enabled — share the profile, leave the dependency unprofiled, or use `required: false`."
tags: [configuration]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:08:31.724651Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:31.724651Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Compose v5.6.0, buildx v0.38.0"}
---

**What.** Use `profiles:` to mark services that should only start in
specific scenarios — debug tools, monitoring, alternative backends.

**Why.** Without profiles, `docker compose up` starts everything, including
heavyweight optional services. Profiles let you have one `compose.yml` that
covers dev, debug, and full-stack scenarios without splitting into
override files for every variation.

**How.**

```yaml
services:
  api:
    build: .

  postgres:
    image: postgres:16-alpine

  redis:
    image: redis:7-alpine
    profiles: ["cache"]            # only starts with --profile cache

  jaeger:
    image: jaegertracing/all-in-one:latest
    profiles: ["debug"]            # only starts with --profile debug

  mailhog:
    image: mailhog/mailhog
    profiles: ["debug", "email"]   # in multiple profiles
```

```bash
docker compose up                          # api + postgres only
docker compose --profile debug up          # adds jaeger + mailhog
docker compose --profile cache --profile debug up   # everything
```

**Dependencies don't cross into an inactive profile.** A `depends_on`,
`links` or `service:` reference to a service whose profile is
not active does not enable that service. Compose fails instead:
`service "b" depends on undefined service "a": invalid compose project`
(rc=1 on Compose v5.6.0). Put a service and its dependencies in a shared
profile, leave the dependency without a profile, or mark the edge
`required: false` (COMPOSE-001), which let the same project start.

`extends` is different: the extending service inherits the base service's
`profiles`, so it is silently inactive whenever none of them is active
(no error). Checked on Compose v5.6.0: `child: {extends: base}` with `base`
in profile `dbg` was missing from `docker compose config --services`
without `--profile dbg` (rc=0), and present with it.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/reference/compose-file/profiles.md

> With `extends`, the extending service
> inherits the `profiles` of the service it extends, so it is inactive when none of them is active.

Cite: [Using profiles with Compose](https://docs.docker.com/compose/how-tos/profiles/),
[compose reference — profiles](https://docs.docker.com/reference/compose-file/profiles/).

**When NOT to apply.** When the variations are large enough to deserve
their own `compose.override.yml` or `compose.prod.yml`. Profiles are for
small flavor-toggles within one logical environment.
