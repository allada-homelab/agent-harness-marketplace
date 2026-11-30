---
type: Best-Practice Rule
title: Positional args in log calls; never f-strings
description: Pass positional args to log methods (`logger.info("user %s", user_id)`); never f-strings, `.format()`, `%` or `+` (ruff `G004`/`G001`-`G003`). Defers the formatting (argument expressions still run, so guard expensive ones with `isEnabledFor`); preserves Sentry / aggregator grouping.
tags: [logging, performance]
---

**What.** Pass interpolation args as positional parameters:

```python
# RIGHT
logger.info("User %s logged in from %s", user_id, ip_address)

# WRONG — f-string
logger.info(f"User {user_id} logged in from {ip_address}")
```

The same rule applies to `.format()`, `%` formatting, and any other
form of pre-formatting the message string.

**Why.** Three concrete failures from f-strings in log calls:

1. **Formatting cost is paid even when the level is disabled.**
   An f-string is built before the call, every time. Positional args
   defer only the `%`-formatting: the argument expressions still run.
   `logger.debug("State: %s", expensive_compute())` calls
   `expensive_compute()` on every call, even with the logger at INFO
   (confirmed on 3.15.2). Guard expensive arguments with
   `if logger.isEnabledFor(logging.DEBUG):`, as the
   [logging HOWTO's Optimization section](https://docs.python.org/3/howto/logging.html#optimization)
   shows.
2. **Sentry / log aggregator grouping breaks.** Sentry, Datadog,
   and similar tools group log events by the *message template*.
   With positional args, the template is `"User %s logged in from %s"`
   — one event with many occurrences. With f-strings, every distinct
   `user_id` produces a different message string, and the aggregator
   sees each as a unique event. You lose the ability to count "how
   many users logged in," and the issue list becomes useless.
3. **Linters flag it automatically.** Ruff's
   [`G004`](https://docs.astral.sh/ruff/rules/logging-f-string/)
   (`logging-f-string`) catches f-strings, and `G001` / `G002` / `G003`
   catch `.format()`, `%` and `+` (all stable in ruff 0.17.3); pylint's
   `W1203` (logging-fstring-interpolation) is the pylint equivalent.
   Ignoring the warning is choosing to pay the costs above.

The performance and grouping costs together are significant in
production logging. For a high-volume application, this difference
is on the order of "log aggregator works" vs. "log aggregator is
overwhelmed by cardinality."

**How.**

```python
# Positional args — defers the %-formatting (not the argument expressions)
logger.info("User %s logged in from %s", user_id, ip)

# For expensive args, guard explicitly:
if logger.isEnabledFor(logging.DEBUG):
    logger.debug("Full state: %s", compute_debug_state())

# structlog uses kwargs by design — defers internally
import structlog
log = structlog.get_logger()
log.info("user_logged_in", user_id=user_id, ip=ip)
# emits: {"event": "user_logged_in", "user_id": 42, "ip": "1.2.3.4"}
```

The structlog idiom is **kwargs in log calls** for the same reason
positional args are correct for stdlib — structlog defers
rendering until the processor pipeline runs.

**When NOT to apply.** structlog's `log.info("msg", key=value)`
kwargs pattern is fine — structlog handles deferral internally,
and the kwargs *are* the structured fields, not interpolation
placeholders. The rule is "never f-strings"; structlog kwargs
aren't f-strings.
