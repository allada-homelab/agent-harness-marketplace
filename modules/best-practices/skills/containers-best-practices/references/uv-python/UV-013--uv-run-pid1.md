---
type: Best-Practice Rule
title: Never run `uv run` as production PID 1; put `.venv/bin` on `PATH` and set runtime Python env vars
description: Never run `uv run` as production PID 1; put `/app/.venv/bin` on `PATH`, set `PYTHONUNBUFFERED=1` and `PYTHONDONTWRITEBYTECODE=1` at runtime (after build-time `UV_COMPILE_BYTECODE=1`), and invoke the app directly behind `tini`.
tags: [signals, graceful-shutdown, environment-variables]
x-bp-when: uv
generated: {by: "process:defect-fix", at: "2026-12-21T04:34:04.940848Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:34:04.940848Z", x-bp-against: "CPython 3.14 docs sys.stderr buffering, -u"}
sources:
  - {id: "cpython-sys-stderr", resource: "https://docs.python.org/3/library/sys.html"}
  - {id: "cpython-pythonunbuffered", resource: "https://docs.python.org/3/using/cmdline.html#envvar-PYTHONUNBUFFERED"}
---

**What.** In the final production stage, put `/app/.venv/bin` on `PATH`, set
`ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1`, and invoke the Python
process or installed console script directly behind `tini`
(`ENTRYPOINT ["/usr/bin/tini", "--"]`, `CMD ["python", "-m", "myapp"]`). Never
use `CMD ["uv", "run", ...]` as the production container entrypoint.

**Why.** Using `uv run` in production forces you to ship `uv` in the final
image, adds a wrapper process between PID 1 and your app, and risks `uv`
attempting to check or re-sync the environment on startup unless `--no-sync` is
passed. Meanwhile, omitting `PYTHONUNBUFFERED=1` leaves `stdout` block-buffered when it is not a
terminal (as in a container), so log lines still in the buffer are lost on
`OOMKill`/`SIGKILL`; `stderr`, where tracebacks go, is line-buffered since
Python 3.9 and is unaffected. Setting `PYTHONDONTWRITEBYTECODE=1`
at runtime (after pre-compiling `.pyc` via `UV_COMPILE_BYTECODE=1` in the
builder) keeps the container compatible with `--read-only` rootfs (DOCKER-045).

**How.**

```dockerfile
FROM base AS final
COPY --from=builder --link --chown=10001:10001 /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "myapp"]
```

**When NOT to apply.** Local development targets (`--target dev`) or ad-hoc
`docker compose run` developer scripts where `uv run` convenience outweighs
runtime minimalism.
