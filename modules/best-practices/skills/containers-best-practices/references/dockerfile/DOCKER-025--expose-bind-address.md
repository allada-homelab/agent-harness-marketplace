---
type: Best-Practice Rule
title: "`EXPOSE` should match what `CMD` actually binds"
description: "`EXPOSE` must agree with the port `CMD`/`ENTRYPOINT` actually binds, and containerized servers must bind `0.0.0.0` (not `127.0.0.1`); drift breaks `docker run -P`, compose `expose:`, and published ports."
tags: [network, configuration]
x-bp-when: dockerfile
---

**What.** The `EXPOSE` instruction declares which ports the image
expects to use at runtime. It's *documentation*, not enforcement —
Docker doesn't actually open ports based on `EXPOSE`. But it should
agree with what the running process actually binds, because everything
downstream reads it as truth:

- `docker run -P` (capital P) publishes every `EXPOSE`d port to random host ports.
- Compose `expose:` *adds* ports to the image's `EXPOSE` list; it doesn't replace it.
- Reverse proxies (Traefik with its docker provider) auto-discover ports via `EXPOSE`.
- `docker inspect` and registry UIs surface `EXPOSE` as the "what this image listens on."

When `EXPOSE 8080` but the app binds `:3000`, every one of those
downstream tools is silently lying.

Neither `EXPOSE` nor compose `expose:` gates traffic. Containers on a
shared network reach *any* port the process listens on, declared or
not. Use networks (COMPOSE-007) to restrict who can connect, not
`EXPOSE`.

**Why.** Common failure modes:

- App was rewritten to listen on `8000` but the Dockerfile still says `EXPOSE 8080`. `docker run -P` publishes `8080`, the app is unreachable, and the bug looks like networking when it's documentation drift.
- `EXPOSE 3000 3001 3002` because the engineer copied a template; the app only uses `3000`. Traefik registers all three, the load balancer gets confused.
- `EXPOSE` missing entirely. `docker run -P` does nothing useful; compose can't auto-wire; the image is harder to consume.

**How.** Match `EXPOSE` to what `CMD`/`ENTRYPOINT` binds. Concrete:

```dockerfile
# bad — EXPOSE doesn't match
EXPOSE 8080
CMD ["uvicorn", "app:api", "--host", "0.0.0.0", "--port", "3000"]
```

```dockerfile
# good
EXPOSE 3000
CMD ["uvicorn", "app:api", "--host", "0.0.0.0", "--port", "3000"]
```

If the port is configurable, parameterize — and always use `exec` when a shell
wrapper is unavoidable (DOCKER-013):

```dockerfile
ENV PORT=3000
EXPOSE 3000
CMD ["sh", "-c", "exec uvicorn app:api --host 0.0.0.0 --port \"${PORT}\""]
```

(Even better: read `PORT` inside the application or an entrypoint script that
ends with `exec "$@"`, so `CMD` stays direct exec form.)

**Bind `0.0.0.0`, never `127.0.0.1`.** Frameworks that default to loopback
(`flask run`, `uvicorn`, `vite`, Next.js standalone without `HOSTNAME="0.0.0.0"`,
or Go/Rust servers binding `127.0.0.1:8080`) are unreachable from published
host ports (`-p 8080:8080`) and sibling containers — connections reset even
when `EXPOSE` matches (also DEVC-016, NODE-007). Always bind `0.0.0.0` inside
the container and restrict exposure on the host side via Compose
(`127.0.0.1:8080:8080`, COMPOSE-041).

For images that serve multiple ports (an HTTP API + a metrics
endpoint), `EXPOSE` both, and verify each appears in the actual
listening configuration:

```dockerfile
EXPOSE 3000 9090
CMD ["myapp", "--api-port=3000", "--metrics-port=9090"]
```

**When NOT to apply.** Init / job containers that don't listen on any
port — omit `EXPOSE` entirely rather than declaring something fake.
Dev container base images that don't run a long-lived service also
omit it.
