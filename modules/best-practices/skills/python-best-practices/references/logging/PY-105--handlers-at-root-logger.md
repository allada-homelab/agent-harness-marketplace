---
type: Best-Practice Rule
title: Attach handlers once, at the top of the logger hierarchy
description: Attach handlers once, on the root (or one top-level) logger, and let children propagate; a handler on a propagating child plus one on an ancestor emits every record twice.
tags: [logging, configuration]
x-bp-when: logging-config
---

**What.** Configure handlers on the root logger (or one top-level
application logger) and let child loggers propagate to it. Never add
a handler to a module logger that keeps `propagate=True` while an
ancestor also has one.

**Why.** A record is offered to every handler on the path from its
logger up to the root, so a handler on `app.mod` *and* one on the
root emit each record twice. The
[`Logger.propagate` docs](https://docs.python.org/3/library/logging.html#logging.Logger.propagate)
warn that attaching a handler to a logger and one of its ancestors
"may emit the same record multiple times", and the
[HOWTO](https://docs.python.org/3/howto/logging.html#loggers) says it
is sufficient to configure handlers for a top-level logger. On
3.15.2, `basicConfig()` plus a `StreamHandler` on `app.mod` printed
one `warning("twice")` as both `twice` and `WARNING:app.mod:twice`.
PY-052 covers this for libraries; this rule covers application code.

**How.** Put every handler in the one `dictConfig` (PY-053) and give
child loggers only a level:

```python
import logging.config

logging.config.dictConfig({
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "stdout": {"class": "logging.StreamHandler", "stream": "ext://sys.stdout"},
    },
    "root": {"level": "INFO", "handlers": ["stdout"]},
    "loggers": {
        "myapp.db": {"level": "DEBUG"},   # level only; propagates to root's handler
    },
})
```

Audit: grep for `addHandler(` and for `"handlers"` under `loggers`
entries; each hit on a non-root logger needs `propagate: False` or
removal.

**When NOT to apply.** A logger that deliberately routes to its own
destination (an audit trail, `uvicorn.access` in PY-053) may carry its
own handler, provided it sets `propagate: False` so the record does
not also reach the root handler.
