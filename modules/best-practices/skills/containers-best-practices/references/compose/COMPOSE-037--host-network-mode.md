---
type: Best-Practice Rule
title: "Keep services off `network_mode: host` and `network_mode: bridge`"
description: "Keep ordinary services off `network_mode: host` (host-wide network access, no service DNS, `ports:` silently discarded with a warning) and `network_mode: bridge` (no service-name resolution)."
tags: [network, least-privilege]
x-bp-when: compose
---

**What.** Leave ordinary services on the project network. Use
`network_mode: host` only for tools that need the host's network stack,
and don't use `network_mode: bridge`.

**Why.** With `host`, the container "shares the host's network stack":
it can reach every port on the host and see host traffic. Port mapping
and service-name DNS don't work. Any `ports:` on the service are dropped
with only a warning. On Compose v5.6.0 `config` passed and `up` printed
`Published ports are discarded when using host network mode`, then
started the container (rc=0). So a reader who expects `18080:80` gets
the app on host port 80 instead. `network_mode: bridge` puts the service
on Docker's default bridge, where containers "cannot resolve each other
by service name".

**How.**

```yaml
services:
  api:
    build: .
    ports: ["127.0.0.1:8000:8000"]   # project network + an explicit mapping
  node-exporter:
    image: prom/node-exporter:v1.8.2
    network_mode: host               # host metrics tool: needs the host stack
```

Cite: [Networking in Compose — network mode](https://docs.docker.com/compose/how-tos/networking/#change-the-network-mode),
[compose reference — network_mode](https://docs.docker.com/reference/compose-file/services/#network_mode).

**When NOT to apply.** System-level tools that need the host network,
such as network monitors and node exporters, and high-throughput
services where you have measured the NAT cost.
