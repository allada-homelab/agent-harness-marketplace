---
type: Best-Practice Rule
title: Don't install or use `sudo` in runtime images
description: Don't install or use `sudo` in runtime images; do root work before `USER` and drop privileges with `exec gosu` when a process must start as root.
tags: [least-privilege, permissions]
x-bp-when: dockerfile
---

**What.** Don't install `sudo` in a shipped image or call it from `RUN`,
`ENTRYPOINT`, `CMD` or an entrypoint script. Do root-only setup in `RUN`
steps before the `USER` switch (DOCKER-005). When a process must start as
root and then drop privileges, end the entrypoint script with
`exec gosu <user> "$@"`.

**Why.** Docker's build guide: "Avoid installing or using `sudo` as it has
unpredictable TTY and signal-forwarding behavior that can cause problems"
([USER](https://docs.docker.com/build/building/best-practices/#user)). The
usual setup, a passwordless sudoers entry for the app user, also undoes
DOCKER-005: anyone who gets code execution as that user is one `sudo`
away from root in the container.

**How.**

```dockerfile
# bad — sudo plus a NOPASSWD rule makes the non-root user root-equivalent
RUN apt-get update && apt-get install -y --no-install-recommends sudo \
 && echo 'app ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/app \
 && rm -rf /var/lib/apt/lists/*
USER app
ENTRYPOINT ["sudo", "-E", "/app/start"]
```

```dockerfile
# good — root work happens at build time; the image runs as the app user
RUN mkdir -p /var/lib/app && chown 10001:10001 /var/lib/app
USER 10001:10001
ENTRYPOINT ["/app/start"]
```

For the start-as-root case (fix ownership of a mounted volume, then run
the daemon), Docker's guide uses `gosu`, as its postgres entrypoint does:
`exec gosu postgres "$@"`
([ENTRYPOINT](https://docs.docker.com/build/building/best-practices/#entrypoint)).

**When NOT to apply.** Dev-container images where a human works
interactively and needs `sudo` to install tools. Those images are not
shipped to production.
