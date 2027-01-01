---
type: Best-Practice Rule
title: Libraries add only `NullHandler`; never configure logging
description: Libraries add only `logging.NullHandler()` and configure nothing else. Never call `basicConfig`, never set levels, never add handlers in library code.
tags: [logging, configuration]
x-bp-when: packaged
---

**What.** A library's `__init__.py` (or top-level module) does
exactly one thing related to logging: register a `NullHandler` on
its own logger. Nothing else.

```python
# src/mylib/__init__.py
import logging

logging.getLogger(__name__).addHandler(logging.NullHandler())
```

That's the entire logging setup. Never:

- `logging.basicConfig(...)`
- `logging.getLogger().addHandler(...)` (root logger)
- `logging.getLogger("mylib").setLevel(...)`
- `logging.getLogger("mylib").addHandler(StreamHandler(...))`

**Why.** Logging configuration is the *application's*
responsibility. A library that configures logging poisons every
application that imports it:

1. **`basicConfig` adds a handler to the root logger.** If the
   library is imported before the application configures logging,
   the library's basicConfig wins. The application's later
   `dictConfig` may or may not override (depending on
   `disable_existing_loggers` and timing). Result: duplicate output
   to stderr, or the application's preferred handlers don't run.
2. **Setting a level on the library's logger overrides the app's
   choice.** If `mylib` sets its logger to DEBUG, the application
   can't quiet it to WARNING without explicit overrides — and the
   user usually doesn't know to add them.
3. **Adding handlers in the library causes duplicate output.** The
   library's StreamHandler runs *and* the application's handlers
   run; every log line is duplicated.

`NullHandler` exists precisely for this. With no handler anywhere in
the hierarchy, stdlib falls back to
[`logging.lastResort`](https://docs.python.org/3/library/logging.html#logging.lastResort),
which prints WARNING and above to stderr. A library's no-op
`NullHandler` stops its warnings leaking to stderr when the
application has not configured logging (on 3.15.2, a `warning()`
before adding it printed; one after did not), and leaves the choice
to the application, which adds real handlers and controls the
library's output.

**How.**

```python
# src/mylib/__init__.py
"""mylib — public API."""
import logging

logging.getLogger(__name__).addHandler(logging.NullHandler())

# Re-exports
from mylib.client import Client
__all__ = ["Client"]
```

Library code logs normally throughout:

```python
# src/mylib/client.py
import logging

logger = logging.getLogger(__name__)

class Client:
    def fetch(self, url: str) -> bytes:
        logger.info("Fetching %s", url)
        ...
```

Application configures everything (PY-053):

```python
# src/myapp/__main__.py
import logging.config

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    # ... handlers, formatters
    "loggers": {
        "mylib": {"level": "WARNING"},     # quiet the library
        "myapp": {"level": "DEBUG"},        # verbose for my own code
    },
}
logging.config.dictConfig(LOGGING)
```

**When NOT to apply.** Never. Even small utility libraries follow
this rule — the cost of compliance is one line of code; the cost
of violation can be hours of debugging "why is my log output
duplicated."
