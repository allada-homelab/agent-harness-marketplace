---
type: Best-Practice Rule
title: Address services as `<service>:<container port>`; never hard-code IPs
description: "Address services as `<service>:<container port>` (db:5432, not the published host port), never by container IP; reach the host via `extra_hosts: host.docker.internal:host-gateway`."
tags: [network]
x-bp-when: compose
---

**What.** Services reach each other by service name and *container*
port (`db:5432`), never by container IP and never by the published host
port. Reach the host with
`extra_hosts: ["host.docker.internal:host-gateway"]`, not a hard-coded
address such as the default bridge gateway.

**Why.** Docker assigns container IPs "dynamically from the network's
subnet each time a container starts", so a hard-coded IP breaks after a
restart or recreate. "Networked service-to-service communication uses
the `CONTAINER_PORT`"; for `"8001:5432"`, other services use `db:5432`,
and 8001 exists only on the host. When a peer is recreated, open
connections to the old container are closed, and "it is each
container's responsibility to detect this condition, look up the name
again, and reconnect."

**How.**

```yaml
services:
  api:
    environment:
      DB_HOST: db               # service name, resolved by Compose DNS
      DB_PORT: "5432"           # container port, not the published 8001
    extra_hosts:
      - "host.docker.internal:host-gateway"   # a process on the host
  db:
    image: postgres:18-alpine
    ports: ["127.0.0.1:8001:5432"]            # for host tools only (COMPOSE-041)
```

Give the app a reconnect path (pool pre-ping, retry with backoff) so a
recreated peer doesn't need an app restart.

Cite: [Networking in Compose](https://docs.docker.com/compose/how-tos/networking/).

**When NOT to apply.** Traffic from outside the Compose network, such as
host tools or other machines, uses the published host port.
