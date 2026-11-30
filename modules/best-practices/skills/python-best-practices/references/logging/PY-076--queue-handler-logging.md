---
type: Best-Practice Rule
title: Use `QueueHandler` / `QueueListener` for low-latency async logging
description: Wrap downstream handlers in `QueueHandler` / `QueueListener` (with `atexit.register(listener.stop)` pre-3.12) so log I/O happens off the request thread / event loop. 3.12+ resolves handlers by name in `dictConfig`.
tags: [logging, performance, asyncio]
x-bp-when: logging-config
---

**What.** In services where logging happens on the request path —
async handlers, hot loops in batch jobs — wrap downstream handlers
in a [`QueueHandler`/`QueueListener`](https://docs.python.org/3/library/logging.handlers.html#queuehandler)
pair so the I/O happens off the request thread / event loop.

```python
# logging_config.py — 3.12+ shape
import logging
import logging.config

logging.config.dictConfig({
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": "pythonjsonlogger.json.JsonFormatter",
        },
    },
    "handlers": {
        # The real handler — synchronous I/O to stdout
        "stdout": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "json",
        },
        # Queue-backed front-end; this is what loggers attach to
        "queue": {
            "class": "logging.handlers.QueueHandler",
            "handlers": ["stdout"],          # 3.12+: list resolved via getHandlerByName
            "respect_handler_level": True,
        },
    },
    "root": {"level": "INFO", "handlers": ["queue"]},
})

# dictConfig() builds the QueueListener but does not start it
# (`listener._thread` is None). Until you start it, records pile up
# in the queue and nothing is written.
import atexit

listener = logging.getHandlerByName("queue").listener
listener.start()
atexit.register(listener.stop)   # drain the queue on exit
```

**Why.** Synchronous handler I/O is on the critical path of
whoever calls `logger.info(...)`:

1. **In async code, a slow handler blocks the event loop.** `logger.info()` calls the formatter, then the handler's `emit()` — which may write to stdout, a socket, a file. If stdout is being consumed by a slow sidecar (Fluent Bit, journald under load), the write blocks. The event loop stalls. Other requests queue up behind a log line. This is the same failure mode as PY-040, just with a more surprising trigger ("but it's only a log message").
2. **In threaded code, the GIL is held during `emit()`.** Same blocking story — every thread that wants to log waits behind the slow writer.
3. **Network handlers are the worst offender.** `SysLogHandler`, `HTTPHandler`, and `SocketHandler` synchronously open / send / wait on a socket inside `emit()`. A flaky log endpoint can take down request latency for the whole service.

`QueueHandler` decouples the producer (your code) from the
consumer (the actual I/O). Producer side: a thread-safe / async-safe
`put()` into a `queue.Queue`. Consumer side: `QueueListener` runs
on a dedicated background thread, dequeues records, and runs the
real handlers. If the downstream I/O slows down, the queue grows
but the request path stays fast.

Python 3.12 introduced
[`logging.getHandlerByName()`](https://docs.python.org/3/library/logging.html#logging.getHandlerByName),
which lets `dictConfig` resolve handler names inside a
`QueueHandler` config and build the `QueueListener` for you — the
snippet above uses that. Starting and stopping the listener is still
your job: "After the configuration, the `QueueListener` instance
will be available as the `listener` attribute of the created handler"
([logging.config — Configuring QueueHandler and QueueListener](https://docs.python.org/3/library/logging.config.html#configuring-queuehandler-and-queuelistener)),
and nothing calls `start()` on it. On 3.11 and earlier, you have to
construct the `QueueHandler` / `QueueListener` pair programmatically.

Filters that read `contextvars` (PY-055's `ContextFilter`) go on the
`QueueHandler`, not on the handlers behind it. The QueueHandler's
filters run in the thread that made the logging call; the target
handlers' filters run on the listener thread, where the request's
ContextVar is unset and every record gets the default.

Pair with PY-056: JSON-to-stdout remains the format and
destination; QueueHandler is the *transport* underneath that makes
it safe on the hot path.

**How.**

3.12+ — declarative `dictConfig` (handler resolution by name; works identically
when `"json"` uses `structlog.stdlib.ProcessorFormatter` from PY-056):

```python
import atexit
import logging
import logging.config

logging.config.dictConfig({
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {"()": "pythonjsonlogger.json.JsonFormatter"},
    },
    "handlers": {
        "stdout": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "json",
        },
        "queue": {
            "class": "logging.handlers.QueueHandler",
            "handlers": ["stdout"],
            "respect_handler_level": True,
        },
    },
    "root": {"level": "INFO", "handlers": ["queue"]},
})

# dictConfig built the listener; starting and stopping it is on you.
listener = logging.getHandlerByName("queue").listener
listener.start()
atexit.register(listener.stop)
```

Pre-3.12 — manual `QueueListener`:

```python
import atexit
import logging
import logging.handlers
import queue
import sys

log_queue: queue.Queue[logging.LogRecord] = queue.Queue(-1)   # unbounded; bound it if you prefer to drop
stdout_handler = logging.StreamHandler(sys.stdout)
stdout_handler.setFormatter(JsonFormatter())

listener = logging.handlers.QueueListener(
    log_queue,
    stdout_handler,
    respect_handler_level=True,
)
listener.start()
atexit.register(listener.stop)   # drain the queue on process exit

# Use a QueueHandler as the only handler on the root logger
queue_handler = logging.handlers.QueueHandler(log_queue)
root = logging.getLogger()
root.addHandler(queue_handler)
root.setLevel(logging.INFO)
```

If the queue is bounded (`queue.Queue(maxsize=N)`), the producer
blocks when full — same problem as synchronous I/O. Either use an
unbounded queue and trust the listener to drain it, or use a
bounded queue with `QueueHandler` subclassed to drop on overflow
(losing log records is sometimes preferable to blocking requests;
make the trade-off explicit).

**When NOT to apply.** Three cases:

1. **CLI tools and short-lived scripts.** Logging is synchronous to a terminal; the user *wants* it to flush before the process exits. The queue/listener pair adds a graceful-shutdown burden that earns nothing for a script that runs for 3 seconds.
2. **Tests.** Tests gain nothing from off-thread I/O, and a running listener adds shutdown ordering to every session. The queue itself doesn't break `caplog`: caplog's handler sits on the root logger beside the `QueueHandler` and still receives every record. What breaks it is a `dictConfig` call that runs after caplog attaches (in a fixture, or an app factory the test calls): it replaces the root logger's handlers, queue or not. Configure logging once before tests start, or not at all in test config.
3. **Single-handler stdout logging with no slow sink behind it.** If you're confident the only downstream is an unblocked stdout pipe to a fast collector, the queue indirection is overhead with no upside. The rule fires when you have *any* network handler, file rotation, or slow consumer in the chain — which is most production services, but not all.
