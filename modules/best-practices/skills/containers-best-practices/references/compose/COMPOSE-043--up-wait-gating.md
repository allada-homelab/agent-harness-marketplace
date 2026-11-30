---
type: Best-Practice Rule
title: Gate tests on `docker compose up --wait`, not a sleep
description: Gate tests on `docker compose up -d --wait --wait-timeout N`, not `sleep`; it fails the job on an unhealthy or timed-out service, but only as well as the services' healthchecks.
tags: [testing, health-checks, ci]
x-bp-when: compose
---

**What.** In CI and test scripts, start the stack with
`docker compose up -d --wait --wait-timeout <seconds>` and run the tests
after it returns, instead of `up -d` followed by `sleep N` or a poll loop.

**Why.** `up -d` returns when containers have started, not when they are
ready, so the first test hits a database that isn't accepting connections.
A fixed sleep is wrong both ways: too short and the job is flaky, too long
and every run pays for it. `--wait` blocks until each service is running
or, if it defines a healthcheck, healthy, and fails the command otherwise.
Checked on Compose v5.6.0: a service whose healthcheck took 5 s returned rc=0
after 8.3 s; a service that never passed its healthcheck returned rc=1 with
`container <name> is unhealthy`; with `--wait-timeout 5` and a healthcheck
that kept failing, rc=1 with `application not healthy after 5s`.

**How.**

```bash
docker compose -p "ci-${GITHUB_RUN_ID}" up -d --wait --wait-timeout 120
pytest tests/integration
docker compose -p "ci-${GITHUB_RUN_ID}" down -v
```

`--wait` implies `-d`. A failed wait prints the unhealthy service; follow it
with `docker compose logs` in the job's failure step.

Cite: [docker compose up](https://docs.docker.com/reference/cli/docker/compose/up/).

**When NOT to apply.** Services without a healthcheck: `--wait` returns once
the container is running, which is not the same as ready (COMPOSE-011 puts
healthchecks on the services that need waiting for). Interactive
development, where a plain `up` with logs is what you want.
