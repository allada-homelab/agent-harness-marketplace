---
type: Best-Practice Rule
title: Use the `configs:` block for non-secret configuration files
description: Use the top-level `configs:` block for non-secret config files; pairs cleanly with `secrets:` (SEC-009) and avoids the "single-file bind mount becomes a directory" footgun.
tags: [configuration]
x-bp-when: compose
---

**What.** The top-level `configs:` block mounts files into containers
the same way `secrets:` does — read-only, at a defined path — but for
*non-secret* config (nginx configs, prometheus configs, env-derived
templates, JSON/YAML feature flags).

**Why.** Three reasons to prefer `configs:` over alternatives:

1. **Versus bind mount.** A bind mount of a single file fails if the file doesn't exist (creates a directory in its place — see also DEVC's bind-mount pitfall). `configs:` has well-defined "this file must exist" semantics.
2. **Versus baking into the image.** Lets you swap the config without rebuilding. Useful for tuning nginx, swapping prometheus rules, A/B-ing feature flags.
3. **Versus env vars.** Some apps want a real file (nginx, postgres, java apps with `-Dconfig.file=`). `configs:` is the cleanest way to deliver it.

**How.**

```yaml
services:
  proxy:
    image: nginx:1.27-alpine
    configs:
      - source: nginx_conf
        target: /etc/nginx/conf.d/default.conf
        mode: 0444    # read-only for everyone
    ports: ["80:80"]

  prometheus:
    image: prom/prometheus
    configs:
      - source: prom_conf
        target: /etc/prometheus/prometheus.yml

configs:
  nginx_conf:
    file: ./nginx/default.conf

  prom_conf:
    # Inline content (small configs)
    content: |
      global:
        scrape_interval: 15s
      scrape_configs:
        - job_name: 'app'
          static_configs:
            - targets: ['api:8080']
```

Cite: [compose-file/configs](https://docs.docker.com/reference/compose-file/configs/).

Sources:

- **`file: ./path`** — read from a host file path.
- **`content: |\n ...`** — inline content (good for small configs that fit in compose.yml).
- **`environment: VAR`** — read content from a compose env var.
- **`external: true`** — reference a Docker / Swarm config managed outside Compose.

The official nginx image's [envsubst pattern](https://hub.docker.com/_/nginx)
combines `configs:` (or a mount at `/etc/nginx/templates/*.template`)
with the `NGINX_ENVSUBST_TEMPLATE_*` env vars to substitute env
variables at container start — useful when one config needs per-service
parameterization.

**When NOT to apply.** For secrets, use `secrets:` (SEC-009), not
`configs:` — the latter doesn't have the same "don't leak via inspect"
semantics. For huge config files (multi-MB), bind-mount or bake into
image instead — `content:` strings inflate the compose file itself.
