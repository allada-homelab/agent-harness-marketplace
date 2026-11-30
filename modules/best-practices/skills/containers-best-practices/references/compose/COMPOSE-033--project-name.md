---
type: Best-Practice Rule
title: Choose the Compose project name deliberately
description: "Choose the project name deliberately: a unique `-p`/`COMPOSE_PROJECT_NAME` per CI build on shared runners; a fixed top-level `name:` only when volumes must survive any checkout directory, since it makes every worktree share them."
tags: [configuration, ci]
x-bp-when: compose
---

**What.** The project name prefixes every container, network and volume
Compose creates. By default it is the project directory's basename,
lowercased and stripped of characters a project name can't contain.
On a shared CI runner, set a unique name per build with `-p` or
`COMPOSE_PROJECT_NAME`. Set a top-level `name:` only when the stack must
keep the same volumes whatever directory it is checked out in.

**Why.** Checked on Compose v5.6.0: a directory named `My App` gave
project `myapp` and network `myapp_default`. Two CI jobs on the same
runner from directories with the same name share containers, networks
and volumes; Docker's docs recommend "setting the project name to a
unique build number" to prevent that interference. The opposite
mistake: a fixed `name:` makes every worktree and clone share one set of
containers and volumes, so `docker compose down -v` in one wipes the
database of another. Without `name:`, a re-clone into a differently
named directory starts with fresh, empty volumes.

**How.**

```bash
# CI: one isolated project per run, torn down with its volumes
docker compose -p "ci-${GITHUB_RUN_ID}" up -d --wait
docker compose -p "ci-${GITHUB_RUN_ID}" down -v
```

```yaml
# Only when the data must follow the stack, not the checkout directory
name: billing
services:
  db:
    image: postgres:18-alpine
```

Cite: [Specify a project name](https://docs.docker.com/compose/how-tos/project-name/),
[compose reference — name](https://docs.docker.com/reference/compose-file/version-and-name/),
[COMPOSE_PROJECT_NAME](https://docs.docker.com/compose/how-tos/environment-variables/envvars/#compose_project_name).

**When NOT to apply.** One developer and one checkout per stack: the
default directory-based name is fine.
