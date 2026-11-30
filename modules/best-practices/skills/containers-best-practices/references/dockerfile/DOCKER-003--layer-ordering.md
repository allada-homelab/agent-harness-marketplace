---
type: Best-Practice Rule
title: "Order layers cache-friendly: dependency manifests first, source last"
description: "Order layers cache-friendly: dependency manifests first, source last."
tags: [caching, build-performance]
x-bp-when: dockerfile
---

**What.** Copy and install dependencies *before* copying application source.
Layers above the most-frequently-changing file invalidate on every build.

**Why.** Docker's layer cache invalidates a step when its inputs change.
`COPY . .` before `RUN pip install` means every source edit reinstalls every
dependency — turning a 3-second rebuild into a 90-second one.

**How.**

```dockerfile
# good — manifest copied first, deps installed, then source
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-install-project --no-dev
COPY README.md ./
COPY src/ ./src/
RUN uv sync --locked --no-dev
```

```dockerfile
# bad — any source change rebuilds deps
COPY . .
RUN uv sync --locked --no-dev
```

For a packaged Python project the dependency pass needs
`--no-install-project`: without it uv tries to build the project from
manifests alone and fails with "Expected a Python module at
`src/…/__init__.py`". See UV-002 for the full two-pass pattern.

For Node: `COPY package.json package-lock.json ./` then `RUN npm ci`, then
`COPY . .`. Same pattern for Go (`go.mod`/`go.sum`), Rust (`Cargo.toml`/`Cargo.lock`),
etc.

**When NOT to apply.** Almost never. The only case is languages where the
build genuinely needs all source present to resolve dependencies — and even
then a two-pass build often beats single-pass.
