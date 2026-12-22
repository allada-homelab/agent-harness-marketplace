---
type: Best-Practice Rule
title: An explicit `name:` on a volume, network or config is global
description: "An explicit `name:` on a top-level volume, network or config is used verbatim and shared across projects; set it only for deliberately shared resources (with `external: true` in consumers)."
tags: [configuration, volumes, network]
x-bp-when: compose
generated: {by: "process:rules-sweep", at: "2026-12-21T14:16:04.900353Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:31.724651Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Compose v5.6.0, buildx v0.38.0"}
  - {by: "process:rules-sweep", at: "2026-12-21T14:08:59.803052Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Compose v5.6.0, buildx v0.38.0"}
  - {by: "process:rules-sweep", at: "2026-12-21T14:16:04.900353Z", x-bp-against: "docker/docs main@90c1b9e6bb98; uv 0.14.0; Docker Engine 29.9.0, Compose v5.6.0, buildx v0.38.0"}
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

**Shared networks resolve same-named services to any project.** On a
deliberately shared network, every attached project registers its service
names as aliases there, so two projects that each attach a `db` service
make `db` resolve to either container. Observed on Compose v5.6.0: two
projects each attaching `db` to one external network made `nslookup db`
return both containers' addresses. Attach only
the services the other project must reach (the app, never its database).
When same-named services must share the network, set
`use_service_name_alias: false` under the long-syntax `networks` entry
(Compose 5.7.0 and later per the docs' version note; Compose v5.6.0
rejects it with `additional properties 'use_service_name_alias' not allowed`) and give a
distinct `aliases:` name. It changes name resolution only, not isolation,
and a service with no other network that registers its name becomes
unreachable by service name.

Source: https://github.com/docker/docs/blob/90c1b9e6bb9884162748baaccceb78117404dc0e/content/reference/compose-file/container-spec.md

> This is useful when a network is shared by several Compose applications that each define a service with the
> same name: the name would otherwise resolve to a container of any of them.

Cite: [compose reference — use_service_name_alias](https://docs.docker.com/reference/compose-file/container-spec/#use_service_name_alias).

**When NOT to apply.** A resource that several projects share on
purpose, such as a reverse-proxy network or an externally managed
volume. Then name it and mark it `external: true` in the consumers.
