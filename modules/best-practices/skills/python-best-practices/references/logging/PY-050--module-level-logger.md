---
type: Best-Practice Rule
title: Module-level `logger = logging.getLogger(__name__)`
description: "Module-level `logger = logging.getLogger(__name__)` at the top of every file. Never call `logging.info(...)` (root logger) directly: with no root handlers it runs `basicConfig()` for you, so the entry point's own `basicConfig` becomes a no-op. Ruff `LOG015` flags it."
tags: [logging]
---

**What.** Every module that logs creates one module-level logger:

```python
# top of any module that logs
import logging

logger = logging.getLogger(__name__)
```

Never call `logging.info(...)`, `logging.error(...)` etc. directly
— those go to the root logger.

**Why.** Three reasons:

1. **`logging.info(...)` is unidentifiable.** It logs through the root logger with no module context — you can't tell from output which file emitted the message. With a module-level logger, `__name__` becomes the logger name (e.g. `mypackage.handlers.users`), and every output line includes that name.
2. **`logging.info(...)` configures logging behind your back.** When the root logger has no handlers, the module-level `logging.debug/info/warning/error/critical` functions call `basicConfig()` first ([logging docs](https://docs.python.org/3/library/logging.html#logging.debug)), installing a stderr handler. The entry point's later `basicConfig(...)` is then a no-op (PY-053 has the detail). On 3.15.2, after one `logging.info("x")`, `basicConfig(level=logging.DEBUG)` left the root at level 30 with that one stderr handler.
3. **Module-level loggers enable hierarchical filtering.** With `mypackage.handlers.users` as the logger name, you can set `[loggers]` config to silence `mypackage.handlers.*` to WARNING while keeping `mypackage.core.*` at INFO. Root-logger calls can't be filtered this way.

The `__name__` idiom is the convention the
[logging HOWTO](https://docs.python.org/3/howto/logging.html#advanced-logging-tutorial)
recommends.

**How.** Ruff's [`LOG015`](https://docs.astral.sh/ruff/rules/root-logger-call/)
(`root-logger-call`, stable) flags calls on the root logger.

```python
# src/mypackage/handlers/users.py
import logging

logger = logging.getLogger(__name__)
# logger.name is "mypackage.handlers.users"

def create_user(name: str) -> User:
    logger.info("Creating user %s", name)
    ...
```

```python
# Never:
import logging

def create_user(name: str) -> User:
    logging.info("Creating user %s", name)   # root logger; bad
    ...
```

**When NOT to apply.** One-off scripts and `__main__.py` entry
points may call `logging.basicConfig(...)` + `logging.info(...)`
when the simplicity is worth more than the discipline. Library
code never does this; application module-level code never does
this. Only quick scripts.
