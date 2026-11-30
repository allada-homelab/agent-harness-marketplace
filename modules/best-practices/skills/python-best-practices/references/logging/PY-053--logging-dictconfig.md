---
type: Best-Practice Rule
title: "Applications use `dictConfig` with `disable_existing_loggers: False`"
description: "Applications configure via `logging.config.dictConfig(...)` with `disable_existing_loggers: False`. Never use `basicConfig` outside one-off scripts: it is root-only and does nothing once root has handlers unless `force=True`."
tags: [logging, configuration]
x-bp-when: logging-config
---

**What.** Application entry points configure logging via
`logging.config.dictConfig(...)`. Always set
`disable_existing_loggers: False`.

```python
import logging.config

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,    # critical
    "formatters": {
        "json": {
            "()": "pythonjsonlogger.json.JsonFormatter",
            "fmt": "%(asctime)s %(name)s %(levelname)s %(message)s",
        },
    },
    "handlers": {
        "stdout": {
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
            "formatter": "json",
        },
    },
    "root": {"level": "INFO", "handlers": ["stdout"]},
    "loggers": {
        "mylib": {"level": "WARNING"},
        "uvicorn.access": {"level": "WARNING", "propagate": False},
    },
}

logging.config.dictConfig(LOGGING)
```

**Why.** Two failure modes:

1. **`disable_existing_loggers: True` (the default, kept for backward compatibility)** silences any logger created before `dictConfig` ran — which is nearly every module-level logger in a typical app. The application starts up, configures logging, and then half the modules can no longer log because their loggers were created during import (before `dictConfig`).
2. **`basicConfig` is one-shot and root-only.** It configures only the root logger (it accepts several handlers via `handlers=`), with no per-logger level overrides, and it [does nothing once the root logger already has handlers](https://docs.python.org/3/library/logging.html#logging.basicConfig) unless `force=True`. So an earlier `logging.info()` (which calls `basicConfig()` itself, see PY-050) or an imported library's `basicConfig` silently wins. On 3.15.2 a second `basicConfig(level=logging.DEBUG)` left the root at level 30; with `force=True` it set 10. It's fine for a 50-line script; it's wrong for any real application.

`dictConfig` lets you:

- Configure multiple handlers (stdout for INFO, stderr for ERROR, file for audit).
- Set per-logger levels (`mylib` quieter than `myapp`).
- Use filters to add context or redact secrets (PY-055).
- Disable propagation on specific loggers (e.g. `uvicorn.access`
  to avoid duplicating access logs through the root handler).

**How.** Load the config dict from YAML/TOML for environment-specific
control:

```python
# src/myapp/logging_config.py
import logging.config
import yaml
from pathlib import Path

def configure_logging(env: str = "development") -> None:
    path = Path(__file__).parent / f"logging.{env}.yaml"
    config = yaml.safe_load(path.read_text())
    logging.config.dictConfig(config)
```

```yaml
# src/myapp/logging.production.yaml
version: 1
disable_existing_loggers: false
formatters:
  json:
    (): pythonjsonlogger.json.JsonFormatter
    fmt: "%(asctime)s %(name)s %(levelname)s %(message)s"
handlers:
  stdout:
    class: logging.StreamHandler
    stream: ext://sys.stdout
    formatter: json
root:
  level: INFO
  handlers: [stdout]
```

For early failure visibility, configure logging *before* anything
else in your `__main__.py`:

```python
# src/myapp/__main__.py
from myapp.logging_config import configure_logging
configure_logging()       # do this FIRST

from myapp.app import main   # imports happen after config
main()
```

For apps that also use `structlog`, plug
`structlog.stdlib.ProcessorFormatter` into the `formatters` block instead of
`pythonjsonlogger` (see PY-056); either way, `dictConfig` with
`disable_existing_loggers: False` stays the single root configuration.

**When NOT to apply.** One-off scripts where `logging.basicConfig(level=logging.INFO)`
is sufficient. The rule applies to applications with multiple
modules and any operational complexity.
