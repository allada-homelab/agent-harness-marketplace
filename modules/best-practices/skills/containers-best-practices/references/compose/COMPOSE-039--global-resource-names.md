---
type: Best-Practice Rule
title: An explicit `name:` on a volume, network or config is global
description: "An explicit `name:` on a top-level volume, network or config is used verbatim and shared across projects; set it only for deliberately shared resources (with `external: true` in consumers)."
tags: [configuration, volumes, network]
x-bp-when: compose
---

**What.** Don't set `name:` on a top-level volume, network or config
unless the resource is meant to be shared across projects.

**Why.** A `name:` "is used as is and is not scoped with the stack
name". Checked on Compose v5.6.0: projects `bpc47a` and `bpc47b` both
resolved a volume declared `data: {name: bpc_shared_data}` to the same
`bpc_shared_data` volume, while an unnamed `cache` volume became
`bpc47a_cache` and `bpc47b_cache`. Two worktrees, branches or CI jobs
with the first form write to one database volume.

**How.**

```yaml
volumes:
  pgdata: {}                     # becomes <project>_pgdata, isolated per project

networks:
  proxy:
    name: shared-proxy           # deliberately shared with other projects
    external: true               # created outside this project
```

Cite: [compose reference — volumes name](https://docs.docker.com/reference/compose-file/volumes/#name),
[networks name](https://docs.docker.com/reference/compose-file/networks/#name),
[configs](https://docs.docker.com/reference/compose-file/configs/).

**When NOT to apply.** A resource that several projects share on
purpose, such as a reverse-proxy network or an externally managed
volume. Then name it and mark it `external: true` in the consumers.
