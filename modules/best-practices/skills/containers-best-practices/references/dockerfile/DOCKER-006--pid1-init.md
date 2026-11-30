---
type: Best-Practice Rule
title: Use `tini`/`dumb-init` (or `--init`) for proper PID 1 / signal handling
description: Use `tini`/`dumb-init` (or run with `--init`) for proper PID 1 / signal handling.
tags: [signals, graceful-shutdown]
x-bp-when: dockerfile
---

**What.** Linux treats PID 1 specially: it does not get default signal
handlers, and it must reap zombie children. Most applications are not
written to be PID 1. Use a tiny init process (`tini`, `dumb-init`) or run
the container with `--init`.

**Why.** Without a real init, your app may not receive `SIGTERM` from
`docker stop`/Kubernetes — leading to forced `SIGKILL` after the grace
period, lost in-flight requests, corrupted state, and 30-second pod
shutdowns when 1-second would do. Forked child processes can also become
zombies that accumulate over time.

**How.**

```dockerfile
# Option A — bake tini into the image
RUN apt-get update && apt-get install -y --no-install-recommends tini && rm -rf /var/lib/apt/lists/*
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "src.main"]
```

```bash
# Option B — pass --init at run-time. Docker uses tini under the hood
# (the `docker-init` binary on the host, backed by tini), but you can't
# pass tini-specific flags this way. If you need tini args, bake tini in (Option A).
docker run --init myimage
```

Cite: [docker run --init](https://docs.docker.com/reference/cli/docker/container/run/#init).

Wherever `docker run --init` isn't available (Kubernetes and most
orchestrators have no equivalent), bake tini or dumb-init into the image
(Option A). Kubernetes init containers are unrelated: they "run to
completion" before the app containers start
([Init Containers](https://kubernetes.io/docs/concepts/workloads/pods/init-containers/))
and never become the app's PID 1. The Kubernetes-side alternative is
`shareProcessNamespace: true`: the pod's `pause` process becomes PID 1
and reaps zombies, but your process is no longer PID 1, and every
container in the pod can see the others' processes and `/proc`
([Share Process Namespace](https://kubernetes.io/docs/tasks/configure-pod-container/share-process-namespace/)).

Distroless images ship no init: `gcr.io/distroless/python3` runs the
interpreter directly as PID 1, so bake tini into it the same way (copy
the static binary from a builder stage). A few entrypoints do the right
thing without tini (supervisord-style process managers, some language
servers). **Don't
assume a runtime is init-aware just because it's "modern."** Most aren't.
Verify by sending `SIGTERM` and watching shutdown behavior. Node, in
particular, handles SIGTERM/SIGINT in newer versions but does **not** reap
zombie children — if your app forks subprocesses, you still need a real
init.

**When NOT to apply.** When your runtime genuinely provides proper init
behavior (verified, not assumed). Verify by sending `SIGTERM` and
watching the shutdown behavior — don't infer from a version number.
