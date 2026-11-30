---
type: Best-Practice Rule
title: Configure `logging:` with size + rotation on long-lived services
description: Declare `logging:` on long-lived services — prefer the `local` driver (rotates by default); on `json-file` set `max-size` + `max-file`, since it has no size limit and silently fills the host disk.
tags: [logging, resource-limits]
x-bp-when: compose
---

**What.** Production services should declare an explicit logging
configuration that bounds disk usage:

```yaml
services:
  api:
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

Without this, the default `json-file` driver writes container stdout /
stderr to `/var/lib/docker/containers/<id>/<id>-json.log` with **no
size limit and no rotation**. A chatty service running for weeks can
quietly fill the host disk.

**Why.** Three concrete failure modes:

1. **Disk exhaustion takes down the host.** The default json-file log grows forever. A service emitting 1MB/min of access logs hits 1.5GB in a day and 45GB in a month. When `/var/lib/docker` fills, every container on the host degrades — not just the noisy one. Docker daemon itself starts failing, `docker ps` hangs, container restarts loop.
2. **`docker logs` becomes useless.** Without rotation, the log file can be tens of GB. `docker logs <container>` tries to seek through it; depending on the flags, it can stall the daemon for minutes. `docker logs --tail=100` works, but `docker logs` (full dump) is a footgun.
3. **Default-host configuration is *technically* possible but rarely deployed.** You can set rotation defaults in `/etc/docker/daemon.json` (`"log-opts": { "max-size": "10m", "max-file": "3" }`), but most production hosts don't, especially in mixed environments (compose-on-VM, ephemeral CI runners). Per-service `logging:` ensures the bound exists regardless of host config.

The trap is that the failure is **silent until catastrophic**: the
disk fills slowly, monitoring on `df` lags, and the first symptom is
an unrelated container failing to start because the daemon can't write
its own state. Setting `logging:` explicitly is the cheapest possible
fix.

**How.** Docker [recommends the `local` driver](https://docs.docker.com/engine/logging/configure/)
over `json-file`: it rotates by default and uses a more compact format
(`json-file` stays the default only for backwards compatibility). Prefer
it unless a tool reads the JSON log files directly:

```yaml
services:
  api:
    logging:
      driver: local
      options:
        max-size: "10m"
        max-file: "3"
```

If you stay on `json-file`, bound it explicitly — 10MB × 3 files =
30MB max per container, with the most recent 10MB always immediately
available:

```yaml
services:
  api:
    image: ghcr.io/myorg/myapp@sha256:...
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

For chatty access-log services, bump the per-file size but keep file
count modest:

```yaml
services:
  edge-proxy:
    image: nginx
    logging:
      driver: json-file
      options:
        max-size: "100m"
        max-file: "5"
        compress: "true"        # gzip rotated files
```

For very low-volume services where you want longer retention:

```yaml
services:
  scheduler:
    logging:
      driver: json-file
      options:
        max-size: "1m"
        max-file: "20"          # 20MB total, ~weeks of retention at low volume
```

Use a YAML anchor to avoid repeating the block on every service:

```yaml
x-log-defaults: &log-defaults
  logging:
    driver: json-file
    options:
      max-size: "10m"
      max-file: "3"

services:
  api:
    <<: *log-defaults
    image: ghcr.io/myorg/myapp
  worker:
    <<: *log-defaults
    image: ghcr.io/myorg/myapp
    command: ["worker"]
```

If you're shipping logs to a centralized aggregator (Loki, ELK,
Datadog, CloudWatch), switch the driver — and still bound disk on
the local buffer:

```yaml
services:
  api:
    logging:
      driver: journald        # or: fluentd, gelf, awslogs, splunk
      options:
        tag: "myapp.{{.Name}}"
```

With a remote driver, `docker logs` keeps working on Docker Engine ≥20.10
through [dual logging](https://docs.docker.com/engine/logging/dual-logging/):
the daemon keeps a local-driver cache of recent output for every
container regardless of the configured driver (unless disabled with
`cache-disabled`). The cache is bounded, so it is not a substitute for
the aggregator during incidents.

**When NOT to apply.** Two genuine exceptions:

1. **The host's `/etc/docker/daemon.json` already enforces sane defaults.** Per-service `logging:` is then redundant. But verify — many teams *think* their hosts are configured and aren't; an explicit per-service block makes the constraint visible in the compose file itself.
2. **Truly ephemeral one-shot containers** (init jobs, migration runners with `restart: "no"` per COMPOSE-012) — they exit within seconds and produce trivial log volume. The default is fine.

Long-lived services (`restart: unless-stopped`, anything in COMPOSE-009
territory) should always declare `logging:` explicitly.
