---
type: Best-Practice Rule
title: Don't declare the predefined proxy `ARG`s in a Dockerfile
description: Don't declare the predefined proxy `ARG`s (`HTTP_PROXY`, `HTTPS_PROXY`, `NO_PROXY`, ...) in a Dockerfile — `--build-arg` alone works and stays out of `docker history` and the cache key; declaring one writes the proxy URL (often with credentials) into history.
tags: [network, configuration]
x-bp-when: dockerfile
---

**What.** BuildKit predefines the proxy build arguments `HTTP_PROXY`,
`HTTPS_PROXY`, `FTP_PROXY`, `NO_PROXY` and `ALL_PROXY` (and their
lowercase forms). `--build-arg HTTP_PROXY=...` alone makes the build use
the proxy. Don't add `ARG HTTP_PROXY` (or any of the others) to the
Dockerfile.

**Why.** Undeclared, the predefined proxy args are "excluded from the
output of `docker history`" and from the cache key; the docs give the
reason: "reduces the risk of accidentally leaking sensitive
authentication information in an `HTTP_PROXY` variable." Declaring the
`ARG` turns that off: the value "is preserved in the `docker history`,
and changing its value invalidates the build cache." Proxy URLs often
carry a username and password. SEC-014's name patterns don't match
`*_PROXY`, so this leak passes that check. Checked live with
`--build-arg HTTP_PROXY=http://leakproxy.invalid:3128`: `docker history
--no-trunc` showed the URL 0 times without the declaration and 2 times
with `ARG HTTP_PROXY`.

**How.**

```dockerfile
# bad — the proxy URL (and any credentials in it) lands in docker history
FROM alpine:3.22
ARG HTTP_PROXY
RUN apk add --no-cache curl
```

```dockerfile
# good — no declaration; RUN steps still see the proxy
FROM alpine:3.22
RUN apk add --no-cache curl
```

```bash
docker buildx build --build-arg HTTP_PROXY=http://proxy.example.com:3128 .
```

Cite: [Dockerfile reference — predefined ARGs](https://docs.docker.com/reference/dockerfile/#predefined-args),
[build variables — proxy arguments](https://docs.docker.com/build/building/variables/#proxy-arguments).

**When NOT to apply.** A proxy URL with no credentials, declared on
purpose so that a proxy change busts the cache. Never declare one that
carries credentials.
