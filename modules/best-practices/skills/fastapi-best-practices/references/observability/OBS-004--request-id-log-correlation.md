---
type: Best-Practice Rule
title: "`X-Request-ID` reused if safe (else generated), echoed on every response, and stamped on every log line with the active `trace_id`/`span_id`"
description: Reuse a safe `X-Request-ID` (else generate one), store it in both the ContextVar and `scope["state"]` (for 500 handlers), echo it via `MutableHeaders`, and stamp it on every log line with `trace_id`/`span_id`.
tags: [logging, observability]
---

**What.** A `RequestIdMiddleware` (outermost, added last in the app
factory) reuses the caller's `X-Request-ID` when it matches
`[A-Za-z0-9._-]{1,64}`, otherwise generates `uuid4().hex`. It sets a
`request_id` ContextVar for the request, resets it afterwards, and adds
the id to the response headers. A logging filter copies it onto every
record together with the current span's `trace_id` (32 hex) and
`span_id` (16 hex), and the JSON formatter emits them.

**Why.** The request id lets a caller or support ticket point at one
request's log lines. The trace and span ids join those lines to the
trace in the tracing backend, which is how OpenTelemetry correlates logs
with traces. Validating the incoming id stops a caller from injecting
arbitrary text into logs and response headers.
Source: https://github.com/open-telemetry/opentelemetry-specification/blob/v1.61.0/specification/logs/README.md

> This allows to directly correlate logs and traces that correspond to the same execution context.

**How.** The middleware (pure ASGI, see OBS-006):

```python
import re
import uuid
from contextvars import ContextVar

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

# An incoming id is reused only if it's short and plain: it ends up in logs and response headers.
VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")


class RequestIdMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = Headers(scope=scope).get("x-request-id", "")
        rid = incoming if VALID_REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
        # Also store on scope["state"] so outer ServerErrorMiddleware 500 handlers (FAPI-052)
        # can still read request.state.request_id after the ContextVar resets.
        scope.setdefault("state", {})["request_id"] = rid

        async def send_with_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["x-request-id"] = rid
            await send(message)

        reset_token = request_id.set(rid)
        try:
            await self.app(scope, receive, send_with_id)
        finally:
            request_id.reset(reset_token)
```

The filter that stamps every record:

```python
import logging

from opentelemetry import trace


class ContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id.get()
        context = trace.get_current_span().get_span_context()
        record.trace_id = format(context.trace_id, "032x") if context.is_valid else None
        record.span_id = format(context.span_id, "016x") if context.is_valid else None
        return True
```

Add the middleware last (`app.add_middleware(RequestIdMiddleware)` after
instrumenting the app) so it is outermost and every log line of the
request carries the id. Pair with `contextvars` redaction
([PY-055](../../../python-best-practices/references/logging/PY-055--logging-context-redaction.md)),
structured JSON stdout logging
([PY-056](../../../python-best-practices/references/logging/PY-056--production-json-logging.md)),
and non-blocking `QueueHandler` / `QueueListener`
([PY-076](../../../python-best-practices/references/logging/PY-076--queue-handler-logging.md)) —
attach `ContextFilter` to the `QueueHandler` so it runs in the request's
task where the ContextVar and active span are still set.

**When NOT to apply.** Behind a gateway that already assigns the request
id, trust only the gateway's header and drop the client's. If every
consumer of the logs reads trace ids, the separate request id is
optional.
