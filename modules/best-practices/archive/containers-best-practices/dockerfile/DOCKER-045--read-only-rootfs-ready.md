---
type: Best-Practice Rule
title: Build Dockerfiles to be read-only rootfs ready
description: "Make Dockerfiles read-only rootfs ready (paired with SEC-031): pre-compile bytecode/assets at build time, redirect temp/pid/cache paths to `/tmp`, and avoid runtime rootfs writes."
tags: [least-privilege, filesystem]
x-bp-when: dockerfile
generated: {by: "process:rules-sweep", at: "2026-12-21T14:53:59.197219Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T14:53:59.197219Z", x-bp-against: "nginx-unprivileged@2c14cd91735f; Docker Engine 29.9.0"}
---

**What.** Design the image so the container runs cleanly with
`read_only: true` / `docker run --read-only` (SEC-031): pre-compile bytecode
and static assets at build time (`UV_COMPILE_BYTECODE=1` + runtime
`PYTHONDONTWRITEBYTECODE=1`, `python -m compileall`), configure temp/PID/cache
directories under `/tmp` (e.g., Nginx `client_body_temp_path /tmp/client_temp`),
and avoid runtime `mkdir`/`chown` or config-file rewrites against the rootfs.

**Why.** Hardening a container with `read_only: true` at deploy time (SEC-031)
fails immediately with `Read-only file system` if the daemon writes PID files,
sockets, or temp uploads into `/app` or `/var/cache/...` (Python itself
silently skips writing `.pyc` files on an unwritable rootfs, so pre-compiling
bytecode avoids cold-start latency rather than a crash). Making the image
read-only-ready at build time lets operators enable `read_only: true` with a
single `tmpfs: [/tmp]` mount.

**How.**

```dockerfile
# Python runtime: bytecode already compiled at build time; never write .pyc at runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
```

For Nginx (`nginx/nginx-unprivileged`, see NODE-006), redirect `client_body_temp_path`,
`proxy_temp_path`, `fastcgi_temp_path`, `uwsgi_temp_path`, `scgi_temp_path`,
and `pid` under `/tmp` and document the required `tmpfs` mounts (`/tmp`,
`/var/cache/nginx`, `/var/run`).

**When NOT to apply.** Stateful database images or dev containers where the
filesystem is intentionally mutated on startup.
