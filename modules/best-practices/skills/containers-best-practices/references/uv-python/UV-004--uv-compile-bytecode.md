---
type: Best-Practice Rule
title: Set `UV_COMPILE_BYTECODE=1` for production images
description: Set `ENV UV_COMPILE_BYTECODE=1` (or pass `--compile-bytecode`) for production images; trades a bit of build time for noticeably faster cold starts.
tags: [performance, build-performance]
x-bp-when: uv
---

**What.** Compile `.py` files to `.pyc` bytecode at build time so the
runtime doesn't pay the compile cost on first import. Either flag the
sync command or set the env var globally for the build stage.

**Why.** Python compiles source to bytecode on first import and caches
the result. In a fresh container, that compile happens during the
critical first-request window. For cold-start-sensitive workloads
(serverless, scale-to-zero, dev containers), pre-compiling at build time
shaves seconds off startup. Quoting the uv guide: "Compiling Python
source files to bytecode is typically desirable for production images as
it tends to improve startup time (at the cost of increased installation
time and image size)."

**How.** Per-command flag:

```dockerfile
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --compile-bytecode
```

Or set it once for the stage:

```dockerfile
ENV UV_COMPILE_BYTECODE=1

RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev
```

Cost: image is ~10–30% larger (the `.pyc` files), build is 2–5 s slower.
Benefit: cold-start latency drops by hundreds of ms to seconds depending
on dependency tree size.

**When NOT to apply.** Dev images where rebuild speed matters more than
runtime startup. Images built for a single one-shot job where startup
cost amortizes over a long run.
