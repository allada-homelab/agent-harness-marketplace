---
type: Best-Practice Rule
title: Override files append to lists; use `!override` / `!reset` to replace
description: Override files append `ports`/`expose`/`dns`/`tmpfs` and merge volumes/secrets/configs by target; use `!override` / `!reset` to replace or clear a list, and check the merge with `docker compose config`.
tags: [configuration]
x-bp-when: compose
---

**What.** When Compose merges files (several `-f` flags, or the
auto-loaded `compose.override.yaml`), know which fields append and which
replace. To replace a list in an override, tag it `!override`; to clear
it, use `!reset []`.

**Why.** An override that looks like it *changes* a value often *adds*
one:

- `ports`, `expose`, `external_links`, `dns`, `dns_search` and `tmpfs`
  are concatenated.
- `volumes`, `secrets` and `configs` merge by `target`; `ports` merge by
  `{ip, target, published, protocol}`. An entry with a new key is
  appended.
- `command`, `entrypoint` and `healthcheck.test` are replaced by the
  last file.
- Relative paths in every file resolve from the directory of the first
  `-f` file, not from the override's own directory.

Checked on Compose v5.6.0: a base `ports: ["8080:80"]` plus an override
`ports: ["8443:443"]` published both ports, while the override's
`command` replaced the base one. With `ports: !override ["8443:443"]`
only 8443 was published.

**How.**

```yaml
# compose.prod.yaml
services:
  web:
    ports: !override
      - "8443:443"      # replaces the base list instead of adding to it
    volumes: !reset []  # drops the base file's dev bind mounts
```

Review the merged result with `docker compose -f … config` (COMPOSE-030).

Cite: [Merge Compose files](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/),
[compose-file merge reference](https://docs.docker.com/reference/compose-file/merge/).

**When NOT to apply.** When adding to the base list is what you want,
such as an extra debug port in the dev overlay, plain merge is correct.
