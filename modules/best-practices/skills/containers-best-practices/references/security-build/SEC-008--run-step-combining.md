---
type: Best-Practice Rule
title: Combine related `RUN` steps; don't chase a minimum layer count
description: Combine related `RUN` steps (install + cleanup in one layer), not unrelated ones; layer count itself isn't the goal.
tags: [image-size, caching]
x-bp-when: dockerfile
---

**What.** Combine related steps into a single `RUN`, but don't chain
unrelated work just to save a layer.

**Why.** Each `RUN` produces a new layer, and files a layer writes
persist in the image even if a later `RUN` deletes them. Layer *count*
itself is no longer the target — Docker's best-practices guide dropped
its "minimize the number of layers" advice in favor of multi-stage builds
and build-cache ordering. The classic example:

```dockerfile
# bad — temporary apt lists persist in layer 1, deleted in layer 2 but still occupy space
RUN apt-get update && apt-get install -y curl
RUN rm -rf /var/lib/apt/lists/*
```

```dockerfile
# good — install and clean in one layer
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl \
 && rm -rf /var/lib/apt/lists/*
```

But don't take this to the extreme:

```dockerfile
# also bad — chains unrelated work, breaks cache reuse
RUN apt-get update && apt-get install -y curl \
 && curl -L https://example.com/installer.sh | sh \
 && pip install foo bar baz \
 && git clone https://github.com/me/repo \
 && make build
```

A single change to any of those busts the whole layer's cache. Split by
logical concern.

**How.**

- Combine: install + cleanup of the same package manager.
- Combine: download + verify + extract + cleanup of a single tool.
- Separate: distinct package managers, distinct logical phases, anything you want to cache independently.

```dockerfile
# system packages — combined install + cleanup
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential libpq-dev \
 && rm -rf /var/lib/apt/lists/*

# language deps — separate, cached against pyproject.toml/uv.lock
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# source — last, busts cache on any code change
COPY src/ ./src/
```

**When NOT to apply.** Tiny one-line `RUN`s where combining would hurt
readability without saving anything meaningful. The goal is *layer hygiene*,
not minimum layer count.
