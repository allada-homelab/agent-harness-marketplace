---
type: Best-Practice Rule
title: Avoid `chmod 777` / `chmod -R 777`
description: Avoid `chmod 777` / `chmod -R 777`; almost always masks a UID mismatch that wants `chown` instead.
tags: [permissions, least-privilege]
x-bp-when: dockerfile
---

**What.** `chmod 777` and `chmod -R 777` grant world-readable,
world-writable, world-executable permissions to files or directories.
Almost always wrong; almost always papering over a different bug.

**Why.** Three reasons it's a red flag:

1. **It usually masks a UID mismatch.** The Dockerfile creates a file as root, then later switches `USER 10001`, and the non-root user can't write to the path. The right fix is `chown 10001:10001` (or `--chown=10001:10001` on `COPY`), not `chmod 777`. The latter "works" but leaves every other process in the container able to write the path too.
2. **Security boundary inside the container.** Multi-process containers, sidecars, and capability-restricted services rely on file permissions as one of the few in-container isolation mechanisms. World-writable everywhere collapses that boundary.
3. **It's a tell for cargo-culted fixes.** When a Dockerfile contains `chmod -R 777 /app`, the previous engineer probably hit a permission error, googled, found a Stack Overflow answer suggesting `chmod 777`, and moved on without understanding the actual UID/GID setup. That same misunderstanding is usually buried elsewhere in the Dockerfile too.

**How.** What to flag:

```dockerfile
# all of these are red flags
RUN chmod 777 /app
RUN chmod -R 777 /var/lib/myapp
RUN chmod 0777 /run/myapp
```

What to do instead — match the user that will run the app:

```dockerfile
# Create the app group and user, and use numeric --chown on COPY (DOCKER-005, DOCKER-040)
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --home-dir /app --shell /usr/sbin/nologin app
COPY --link --chown=10001:10001 src/ /app/src/

# Or chown directories created inside the same RUN
RUN mkdir -p /var/lib/myapp \
 && chown 10001:10001 /var/lib/myapp

USER 10001:10001
```

For genuinely shared mutable state between users (rare in
containers — usually a sign you should split the container), use group
permissions and `chmod g+rwX`, not `0777`:

```dockerfile
RUN groupadd --gid 10000 shared \
 && mkdir -p /shared \
 && chown :shared /shared \
 && chmod 2775 /shared        # setgid + group rwx
```

**When NOT to apply.** Genuinely public-readable / public-executable
*world-readable only* (`chmod 755` / `chmod 644`) is fine and the
common case. The rule targets `0777` specifically. A documented
exception with a comment explaining *why* (e.g. "tmpfs mount shared
between two unrelated UIDs because the upstream tool hardcodes
ownership") is acceptable but rare.
