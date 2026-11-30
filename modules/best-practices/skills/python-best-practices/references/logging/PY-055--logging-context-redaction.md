---
type: Best-Practice Rule
title: Context via `contextvars`; redact secrets at filter/formatter
description: Propagate context (`request_id`, `user_id`) via `contextvars` + a `logging.Filter` (or `structlog.contextvars`; avoid Starlette `BaseHTTPMiddleware`, `OBS-006`). Redact secrets at the formatter/filter, not call sites.
tags: [logging, secrets, observability]
x-bp-when: logging-config
---

**What.** Two patterns:

1. **Per-request context (request_id, user_id, trace_id) propagates via `contextvars`,** not function arguments. Inject into log records via a `logging.Filter` (stdlib) or `structlog.contextvars.bind_contextvars()` (structlog).
2. **Secret redaction happens at the filter or formatter level,** not at call sites. Don't trust developers to remember to redact tokens / passwords / keys at every log call.

**Why.** Two failure modes from getting either wrong:

**Without contextvars:** Either you pass `request_id` as a kwarg to
every function — error-prone, noisy, and breaks when one library
forgets — or you use thread-locals, which break under asyncio. Or
you stuff it into globals, which break under concurrency. contextvars
(PEP 567) is the modern answer: per-task / per-thread state with
proper async propagation.

**Without filter-level redaction:** A single `logger.info("Auth: %s", auth_header)`
that someone added to debug an issue and forgot to remove leaks
production credentials. Call-site redaction is impossible to audit
— you can't grep "did anyone log a password" because anyone *could
have* and the obligation was on them. Filter-level redaction is
*centralized*: every record passes through the filter, every log
output is sanitized regardless of what the call site did.

**How.** Context via contextvars:

```python
# src/myapp/context.py
from contextvars import ContextVar
request_id: ContextVar[str] = ContextVar("request_id", default="-")
user_id: ContextVar[str] = ContextVar("user_id", default="-")
```

```python
# Filter that injects contextvar values into every log record
import logging
from myapp.context import request_id, user_id

class ContextFilter(logging.Filter):
    def filter(self, record):
        record.request_id = request_id.get()
        record.user_id = user_id.get()
        return True
```

```python
# dictConfig adds the filter to every handler
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "context": {"()": "myapp.logging.ContextFilter"},
    },
    "formatters": {
        "default": {
            "format": "%(asctime)s [%(request_id)s/%(user_id)s] %(levelname)s %(name)s: %(message)s",
        },
    },
    "handlers": {
        "stdout": {
            "class": "logging.StreamHandler",
            "filters": ["context"],
            "formatter": "default",
        },
    },
    "root": {"level": "INFO", "handlers": ["stdout"]},
}
```

Behind a `QueueHandler` (PY-076), put `"filters": ["context"]` on the
`queue` handler instead of `stdout`. A filter on a handler behind the
queue runs on the listener thread, where the ContextVar is unset, so
every record logs the default `-`. The QueueHandler's own filters run in
the thread that made the logging call.

structlog has a cleaner pattern for the same thing:

```python
import structlog
from structlog.contextvars import bind_contextvars, clear_contextvars

# At request entry:
clear_contextvars()
bind_contextvars(request_id=req.id, user_id=req.user_id)

# All subsequent logger calls in this context automatically include those:
log = structlog.get_logger()
log.info("user_lookup", username="alice")
# → {"event": "user_lookup", "username": "alice", "request_id": "...", "user_id": "..."}
```

Redaction filter:

```python
import re
import logging

class RedactingFilter(logging.Filter):
    PATTERNS = [
        (re.compile(r'(password["\s:=]+)\S+', re.I), r'\1***'),
        (re.compile(r'(Bearer\s+)\S+'), r'\1***'),
        (re.compile(r'(api[-_]?key["\s:=]+)\S+', re.I), r'\1***'),
        (re.compile(r'(token["\s:=]+)\S+', re.I), r'\1***'),
        (re.compile(r'(secret["\s:=]+)\S+', re.I), r'\1***'),
    ]

    def filter(self, record):
        msg = record.getMessage()
        for pattern, replacement in self.PATTERNS:
            msg = pattern.sub(replacement, msg)
        record.msg = msg
        record.args = ()       # already interpolated; prevent re-interpolation
        return True
```

In FastAPI / Starlette services, set request-scoped `ContextVar`s in pure ASGI
middleware rather than `BaseHTTPMiddleware` (which runs in a separate task and
drops context mutations) and propagate `X-Request-ID` plus OTel trace IDs — see
[OBS-004](../../../fastapi-best-practices/references/observability/OBS-004--request-id-log-correlation.md) and
[OBS-006](../../../fastapi-best-practices/references/observability/OBS-006--pure-asgi-middleware-contextvar.md).

**When NOT to apply.** Internal dev tools and one-off scripts may
not need either pattern — the cost-benefit isn't there. The rule
applies to production-bound services where audit trails and
multi-tenant context propagation actually matter.
