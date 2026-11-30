---
type: Best-Practice Rule
title: "`logger.exception()` only inside `except`; `exc_info=exc` elsewhere"
description: "`logger.exception(\"msg\")` inside `except` blocks; outside `except`, pass the exception object: `logger.error(\"msg\", exc_info=exc)`. `exception()` or `exc_info=True` outside `except` logs `NoneType: None`. Ruff `LOG004` / `LOG014` enforce it."
tags: [logging, error-handling]
---

**What.** Two related rules:

- `logger.exception("msg")` captures the current exception and traceback. Use it **only inside an `except` block** — it's shorthand for `logger.error("msg", exc_info=True)`.
- For logging exceptions stored elsewhere (caught in one function, logged in another), pass the exception object: `logger.error("msg", exc_info=the_exc)`. `exc_info=True` outside `except` logs `NoneType: None`, just like `exception()` (confirmed on 3.15.2).

```python
# RIGHT — inside except
try:
    risky_operation()
except ValueError:
    logger.exception("Risky operation failed")    # captures traceback

# RIGHT — error logging with full context
def handle_failure(exc: Exception):
    logger.error("Background task failed", exc_info=exc)

# WRONG — logger.exception() outside except block
logger.exception("Something happened")   # logs "NoneType: None" as the traceback
```

**Why.** Three failure modes:

1. **`logger.exception()` — or `exc_info=True` — outside `except`** logs the literal string `NoneType: None` as the "traceback" — there is no current exception, so `sys.exc_info()` returns `(None, None, None)`. This is loud confusing noise; the message looks like an error but the "traceback" is meaningless.
2. **`logger.error("msg")` inside `except` without `exc_info`** logs the message *without the traceback*. The actual cause is invisible. This is the most common form of "we logged an error but I can't tell what went wrong" — the message says "Failed to do X" but the actual exception (`ConnectionRefusedError`? `JSONDecodeError`? `AssertionError`?) is lost.
3. **Bare `raise` in `except` after logging** logs the exception at the catch site *and* lets it propagate to be logged again at the framework level. Pick one: catch + log + handle, or let it propagate. Logging it twice produces duplicate stack traces in production logs.

**How.** Ruff enforces both halves:
[`LOG004`](https://docs.astral.sh/ruff/rules/log-exception-outside-except-handler/)
(`log-exception-outside-except-handler`) and
[`LOG014`](https://docs.astral.sh/ruff/rules/exc-info-outside-except-handler/)
(`exc-info-outside-except-handler`), both stable in ruff 0.17.3.

```python
import logging
logger = logging.getLogger(__name__)

# Pattern 1: catch, log, return graceful failure
try:
    result = call_external_api()
except RequestException:
    logger.exception("External API call failed")
    return None     # graceful degradation

# Pattern 2: catch, log, re-raise (avoid in most cases — let
# the framework log it if you can't add useful context)
try:
    result = call_external_api()
except RequestException as exc:
    logger.exception("External API call failed during user lookup")
    raise UserLookupError("Could not fetch user profile") from exc

# Pattern 3: log later (different scope)
async def background_worker():
    while True:
        try:
            await process_one()
        except Exception as exc:
            failures.append(exc)

def report_failures(failures: list[Exception]):
    for exc in failures:
        logger.error("Background job failed", exc_info=exc)
```

**When NOT to apply.** When you really just want a message without
a traceback — `logger.error("Custom check returned false")` is
fine. The rule says "include `exc_info` *when you intend to log an
exception*", not "always include `exc_info`."
