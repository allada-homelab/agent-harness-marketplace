---
type: Best-Practice Rule
title: Use `include:` for modular compose stacks
description: Use the `include:` directive (Compose ≥2.20) to compose modular sub-applications into a parent project; distinct from `extends:` (single-service) and `-f` (file-level merge). A redeclared included service silently merges — customize via a per-include override path. Remote `oci://` sources need Compose ≥2.40.2, which has the security fix.
tags: [configuration, monorepo]
x-bp-when: compose
---

**What.** Compose v2.20+ supports a top-level `include:` directive that
pulls in one or more *separate* compose files as part of the current
project. Each included file is a complete compose document — its
services, networks, volumes, configs, and secrets all become part of
the parent project.

```yaml
# compose.yaml — the root project
include:
  - path: ./infra/database.yaml
  - path: ./infra/cache.yaml

services:
  api:
    build: .
    depends_on:
      postgres:
        condition: service_healthy
```

Relative paths in an included file resolve from **the included file's
location**, not the root project's. That's a deliberate design choice:
each sub-application is self-contained — its `build:` contexts,
`env_file:` paths, and `volumes:` host paths all stay relative to where
it lives.

Cite: [compose-file/include](https://docs.docker.com/reference/compose-file/include/),
[Include how-to](https://docs.docker.com/compose/how-tos/multiple-compose-files/include/).

**Why.** Before `include:`, two patterns existed for splitting a
compose project across files, both with real downsides:

1. **`-f file1.yaml -f file2.yaml` on the CLI.** File-level merge —
   services with the same name combine. Works, but every operator has
   to remember the file list, and relative paths in the override file
   resolve from the *first* file's directory (not the override's),
   which causes confusing path bugs.
2. **`extends:` per service (COMPOSE-010).** Service-level inheritance.
   Works for sharing one service's config, but doesn't help when you
   want to import a whole sub-stack (db + migrator + admin UI as a
   unit).

`include:` fixes both. The included file is its own coherent
sub-application; it can be developed and tested independently
(`docker compose -f infra/database.yaml up`), and dropped into a
larger project with one line. It's the right primitive for the
"shared infra block reused across several apps" pattern.

**Remote sources.** Compose can also resolve a Compose application
published as an OCI artifact — `include: - oci://registry/org/app:tag`
in a file ([include how-to](https://docs.docker.com/compose/how-tos/multiple-compose-files/include/)),
or `docker compose -f oci://registry/org/app:tag up` on the CLI, which
shipped in [Compose v2.30.0](https://github.com/docker/compose/releases/tag/v2.30.0)
(and Git sources the same way).

**Security note.** [CVE-2025-62725](https://github.com/docker/compose/security/advisories/GHSA-gv8h-7v7w-r22q)
(October 2025) was a path traversal in the resolution of **any** remote
OCI compose artifact — `include: oci://`, `-f oci://`, or anything else that
pulls one: attacker-controlled layer annotations let the artifact write
files outside Compose's cache directory. Local `path:` includes were never
affected. Fixed in Compose v2.40.2 — see COMPOSE-028 before using a remote
source.

**How.** Simple project structure:

```
.
├── compose.yaml              # root project — composes the pieces
├── infra/
│   ├── database.yaml         # postgres + migrator
│   └── cache.yaml            # redis
└── services/
    ├── api/
    │   ├── Dockerfile
    │   └── compose.yaml      # api service block — runnable standalone too
    └── worker/
        ├── Dockerfile
        └── compose.yaml
```

```yaml
# compose.yaml
include:
  - path: ./infra/database.yaml
  - path: ./infra/cache.yaml
  - path: ./services/api/compose.yaml
  - path: ./services/worker/compose.yaml
```

```yaml
# services/api/compose.yaml
services:
  api:
    build: .          # resolves to ./services/api/ (relative to *this* file)
    env_file:
      - .env          # resolves to ./services/api/.env
    depends_on:
      postgres:
        condition: service_healthy
```

For passing environment from the parent to the included file, use the
expanded include form:

```yaml
include:
  - path: ./services/api/compose.yaml
    project_directory: .                 # override the relative-path base
    env_file: ./.env                     # vars available to the included file
```

**A redeclared service merges with the included one.** If the including
file declares a service that an included file also declares, Compose
v5.6.0 neither errors nor warns, although the docs say it does (the
how-to says error, the reference says warning). The two definitions
merge: scalars from the including file win, and lists and maps combine.
In a live check the main file's `image:` won, the included file's
`command:` survived, and both files' `environment:` entries were
present. To customize an included model on purpose, list an override
file in that include's `path:`. Alternatively use `compose.override.yaml`.
Either way, review the result with `docker compose config`.

```yaml
include:
  - path:
      - third-party/compose.yaml
      - third-party.override.yaml   # local override for the included model
```

`include:` differs from `extends:` (COMPOSE-010) in scope:

| Feature | Scope | Use when |
|---|---|---|
| `include:` | File-level — pulls in a whole compose document | Composing sub-applications; sharing infra across projects |
| `extends:` | Service-level — merges one service's config from another file | Deduplicating boilerplate across services within one project |
| `-f file1 -f file2` | File-level merge by CLI argument | Environment-specific overrides (`compose.prod.yaml`); the dev overlay is the auto-loaded `compose.override.yml` (COMPOSE-005) |

**When NOT to apply.**

- Single-file compose projects — `include:` is overkill when the whole stack already fits in one `compose.yaml`.
- When you want environment-specific *overrides* of the same services (dev vs prod). Use `compose.override.yml` (COMPOSE-005) or `-f compose.prod.yaml`; `include:` is for composing distinct sub-applications, not overlaying variants of the same one.
- Compose versions older than v2.20 — the directive is unknown and the parser errors out. Pin a recent Compose in CI or fall back to multi-file `-f` invocations.
