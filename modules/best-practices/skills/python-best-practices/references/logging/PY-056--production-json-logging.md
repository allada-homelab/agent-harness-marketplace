---
type: Best-Practice Rule
title: "Production: JSON to stdout, no in-process rotation, structlog for apps"
description: "Production: JSON to stdout, no in-process rotation — let the container/systemd handle log capture and rotation. Application code uses `structlog` (`WriteLoggerFactory` or stdlib `ProcessorFormatter` with `QueueHandler`, `dict_tracebacks` before the renderer, no deprecated `AsyncBoundLogger`); library code uses stdlib `logging`."
tags: [logging, observability, configuration]
x-bp-when: logging-config
---

**What.** Three intertwined recommendations for production logging:

1. **Output is JSON (or logfmt) to stdout.** No per-line text format; no in-process file rotation.
2. **No `RotatingFileHandler` / `TimedRotatingFileHandler`.** Let the container orchestrator (Docker, systemd, Kubernetes) handle log capture and rotation.
3. **Application code uses `structlog`; library code uses stdlib `logging`.**

```python
# Production logging config — structlog with JSON output to stdout
import logging
import structlog

structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.dict_tracebacks,   # without it: {"exc_info": true, ...}
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
    logger_factory=structlog.WriteLoggerFactory(),
    cache_logger_on_first_use=True,
)
```

Use `WriteLoggerFactory`, not `PrintLoggerFactory`: when structlog and
a stdlib `StreamHandler` share stdout or stderr, `PrintLogger`'s
`print()` writes the message and the newline separately, so its output
can interleave with the handler's
([structlog: standard library](https://www.structlog.org/en/stable/standard-library.html)).
`structlog.stdlib.add_logger_name` needs a stdlib logger; with
`WriteLoggerFactory` or `PrintLoggerFactory` it raises
`AttributeError: 'WriteLogger' object has no attribute 'name'`
(structlog 26.1.0), so the stdlib-backed How below is where it goes.

Keep `structlog.processors.dict_tracebacks` (or `format_exc_info`)
before the renderer. Without it, `JSONRenderer` emits
`{"exc_info": true, "event": "boom", ...}` and the traceback is lost
([structlog: logging best practices](https://www.structlog.org/en/stable/logging-best-practices.html)).

Do not configure `wrapper_class=structlog.stdlib.AsyncBoundLogger`: the
docs mark it deprecated since 23.1.0. Keep the normal bound logger and
call the `a`-prefixed methods (`await log.ainfo(...)`) where processing
must not block the event loop. This is a documented deprecation only;
structlog 26.1.0 emits no `DeprecationWarning` for it.

**Why.** Three failure modes from getting this wrong:

1. **In-process rotation breaks under multiprocessing and crashes.**
   `RotatingFileHandler` with multiple worker processes has file
   locking issues; you get truncated log files and lost messages.
   When the process is killed mid-rotate, the rotation is incomplete.
   Container orchestrators handle this correctly at the file-system
   level (Docker's logging driver, systemd's journal); doing it
   in-process duplicates effort and creates contention.
2. **Text logs are expensive in aggregators.** Loki, Datadog, and
   ELK can ingest unstructured text but every search costs more —
   the aggregator has to grep through the message body to find
   structured fields. With JSON, fields are pre-extracted; queries
   are O(1) on the field rather than O(text-length) on the line.
3. **stdlib `logging` is fine for libraries but underpowered for
   apps.** stdlib is the universal interop layer — every library
   uses it, and an application's `dictConfig` can capture all of
   it. But for application code, structlog adds: structured kwargs
   per call, easier context propagation (contextvars merge), and
   a composable processor pipeline (redaction, sampling,
   enrichment).

The full picture: stdlib `logging` is the *transport*, structlog
is the *application API* on top of it. Configure stdlib to capture
output from libraries, then structlog (which wraps stdlib) for
your own code. JSON-render at the end.

**How.** End-to-end production setup:

```python
# src/myapp/logging_config.py
import logging.config
import structlog

def configure_logging(level: str = "INFO") -> None:
    # stdlib config — captures library output, routes to stdout as JSON
    logging.config.dictConfig({
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "json": {
                "()": structlog.stdlib.ProcessorFormatter,
                "processor": structlog.processors.JSONRenderer(),
                # stdlib (library) records skip structlog's processors;
                # without this they render as {"event": ...} only
                "foreign_pre_chain": [
                    structlog.stdlib.add_log_level,
                    structlog.stdlib.add_logger_name,
                    structlog.processors.TimeStamper(fmt="iso"),
                    # so stdlib-origin exceptions render as JSON too
                    structlog.processors.dict_tracebacks,
                ],
            },
        },
        "handlers": {
            "stdout": {
                "class": "logging.StreamHandler",
                "stream": "ext://sys.stdout",
                "formatter": "json",
            },
        },
        "root": {"level": level, "handlers": ["stdout"]},
    })

    # structlog config — application API
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.stdlib.add_logger_name,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.dict_tracebacks,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
```

To combine this setup with off-thread I/O (PY-076), add a `QueueHandler`
wrapping `"stdout"` and point `"root"` at `"queue"` instead of `"stdout"`:
`structlog.contextvars.merge_contextvars` runs in the calling thread/task
before `QueueHandler` enqueues the record, so request context is preserved
across the thread hop (add `ContextFilter` from PY-055 on `"queue"` if foreign
stdlib loggers also need contextvars).

```python
# Application code uses structlog
import structlog
log = structlog.get_logger()

log.info("user_logged_in", user_id=42, ip="1.2.3.4")
# → {"event": "user_logged_in", "user_id": 42, "ip": "1.2.3.4",
#    "level": "info", "timestamp": "2026-05-26T10:00:00Z", "logger": "myapp.auth"}
```

```python
# Library code uses stdlib
import logging
logger = logging.getLogger(__name__)

logger.info("HTTP request: %s %s", method, url)
# → routed through the same stdlib handler, JSON-rendered the same way
```

For dev environments, swap `JSONRenderer` for
`structlog.dev.ConsoleRenderer()` to get pretty colored output.

**When NOT to apply.** Two cases:

1. **Libraries take stdlib only.** Don't take a structlog dependency in a library you publish.
2. **Single-user CLI tools.** The output goes to a terminal where humans read it; structured JSON to stdout is wrong because the terminal is the consumer, not a log aggregator. Use `structlog.dev.ConsoleRenderer` or stick with stdlib's text formatter.

Loguru is an alternate ergonomic library for application logging.
It has weaker stdlib interop (third-party library logs require a
custom sink bridge to flow through it), which makes it a worse
choice for production services that depend on many libraries.
Reasonable for solo scripts; structlog for team production code.
