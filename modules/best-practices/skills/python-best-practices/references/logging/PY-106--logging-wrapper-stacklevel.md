---
type: Best-Practice Rule
title: Logging wrappers pass `stacklevel=`
description: A helper that logs on its caller's behalf passes `stacklevel=2` (+1 per extra layer) so records report the caller's file, line and function, not the helper's.
tags: [logging]
---

**What.** A helper function or method that calls `logger.*` on its
caller's behalf passes `stacklevel=` — `2` for a direct wrapper, plus
one per extra layer — so the record reports the caller's file, line
and function, not the helper's.

**Why.** `%(funcName)s`, `%(lineno)d` and `%(pathname)s` come from the
frame that called the logging method. Without `stacklevel`, every
record from a wrapper points at the wrapper, so the location field
names the same line for every call site. The
[`Logger.debug` docs](https://docs.python.org/3/library/logging.html#logging.Logger.debug)
describe `stacklevel` for exactly this: "used in logging helpers so
that the function name, filename and line number recorded are not
the information for the helper function/method, but rather its
caller." On 3.15.2, a wrapper without it logged `bare:9`; with
`stacklevel=2` it logged `caller:13`.

**How.**

```python
import logging

logger = logging.getLogger(__name__)

def warn(msg: str, *args: object) -> None:
    logger.warning(msg, *args, stacklevel=2)   # report warn()'s caller
```

**When NOT to apply.** Code that calls the logger directly needs
nothing — the default `stacklevel=1` is already the call site. A
`LoggerAdapter` or `Logger` subclass that only overrides `process()` or
`makeRecord()` is not a wrapper frame and needs no adjustment.
