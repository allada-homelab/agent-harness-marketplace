---
type: Best-Practice Rule
title: Gate optional services with `profiles`
description: "Gate optional services with `profiles` (tools, debug, monitoring); a dependency in an inactive profile is an error, not auto-enabled — share the profile, leave the dependency unprofiled, or use `required: false`."
tags: [configuration]
x-bp-when: compose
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
`links`, `extends` or `service:` reference to a service whose profile is
not active does not enable that service. Compose fails instead:
`service "b" depends on undefined service "a": invalid compose project`
(rc=1 on Compose v5.6.0). Put a service and its dependencies in a shared
profile, leave the dependency without a profile, or mark the edge
`required: false` (COMPOSE-001), which let the same project start.

Cite: [Using profiles with Compose](https://docs.docker.com/compose/how-tos/profiles/),
[compose reference — profiles](https://docs.docker.com/reference/compose-file/profiles/).

**When NOT to apply.** When the variations are large enough to deserve
their own `compose.override.yml` or `compose.prod.yml`. Profiles are for
small flavor-toggles within one logical environment.
