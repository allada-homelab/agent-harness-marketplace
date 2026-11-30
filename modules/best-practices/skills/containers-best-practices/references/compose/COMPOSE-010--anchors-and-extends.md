---
type: Best-Practice Rule
title: Use YAML anchors / `extends` instead of duplicating service definitions
description: Use YAML anchors / `extends` instead of duplicating service definitions.
tags: [configuration]
x-bp-when: compose
---

**What.** When multiple services share configuration (the same base image,
the same env vars, the same restart policy), extract a YAML anchor or use
`extends:`.

Note that `extends:` merges a *single service* definition from another
file into the current one — it's service-level reuse. That's distinct
from `include:` (COMPOSE-019), which loads a *whole sub-application*
(its own services, networks, volumes, configs) into the current
project. Use `extends:` to deduplicate a service block; use `include:`
to compose multiple compose files into one project.

**Why.** Copy-paste service definitions drift. A change to the base image
of one service gets forgotten on the other. Anchors and `extends` give one
canonical source.

**How.** YAML anchors (works for any field):

```yaml
x-defaults: &defaults
  restart: unless-stopped
  env_file: [.env]
  logging:
    driver: json-file
    options:
      max-size: "10m"
      max-file: "3"

services:
  api:
    <<: *defaults
    build: .

  worker:
    <<: *defaults
    build: .
    command: ["python", "-m", "src.worker"]
```

`extends:` (more verbose, but more explicit about what's being inherited):

```yaml
services:
  api:
    extends:
      file: compose.base.yml
      service: app-base
```

**When NOT to apply.** Two-service compose files with little overlap —
anchors are over-engineering. Use them when duplication actually exists.
