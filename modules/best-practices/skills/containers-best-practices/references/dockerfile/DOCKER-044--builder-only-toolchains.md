---
type: Best-Practice Rule
title: Keep compilers, `-dev` headers, and full official images strictly in `builder` stages; ship only runtime `.so` libs in `final`
description: Keep compilers, `-dev` headers, and full official images strictly in `builder` stages; copy built artifacts into a non-full minimal `final` stage with only runtime `.so` libraries.
tags: [multi-stage, image-size, least-privilege]
x-bp-when: dockerfile
---

**What.** It is completely fine — and often faster — to use a full official
image (`python:3.13-trixie`, `node:24-trixie`, `golang:1.26-trixie`) or install
`build-essential` and `*-dev` header packages in a **builder stage**, as long
as the **final stage** starts from a non-full minimal base (`*-slim`,
distroless, or `scratch`) and installs only the runtime shared libraries
(e.g., `libpq5`, `libjpeg62-turbo`) needed to execute the compiled artifacts.

**Why.** Two opposite mistakes both hurt teams:
1. Installing `build-essential` and `libpq-dev` in the final stage bloats a 120 MB runtime image to 500–700 MB and leaves `gcc`/`make` for attackers.
2. Fighting a bare `*-slim` image in the builder stage by manually `apt-get install`ing git, compilers, and headers on every cold build when a full official image already provides them — then forgetting to switch back to `*-slim` for the final stage.

**How.**

```dockerfile
# Builder: full image or slim + -dev headers (discarded after build)
FROM python:3.13-trixie@sha256:f25cbd3f7c73c28bdcab476c93c93a2ec90970a8f5b8a7810533654207822390 AS builder
# ... install libpq-dev if needed, compile wheels / uv sync --no-editable ...

# Final: non-full slim image with ONLY runtime shared library (libpq5, no gcc/headers)
FROM python:3.13-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS final
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends libpq5 tini \
 && rm -rf /var/lib/apt/lists/*
COPY --from=builder --link --chown=10001:10001 /app/.venv /app/.venv
```

*(When building a Python venv across `python:3.13-trixie` → `python:3.13-slim-trixie`, verify both stages share the exact same Python minor and `/usr/local/bin/python3` path — prefer sharing `python:3.13-slim-trixie AS base` unless many build tools are needed.)*

**When NOT to apply.** Pure interpreted apps with zero native extensions that
need no compilers even in the builder stage.
