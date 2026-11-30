---
type: Best-Practice Rule
title: "`__init__.py`: explicit `__all__`, no side effects"
description: "`__init__.py`: explicit `__all__` for re-exports; no side effects, no I/O, no global mutation at import time."
tags: [packaging]
---

**What.** Two related conventions for `__init__.py`:

1. If `__init__.py` re-exports names from submodules, list them in `__all__`.
2. Never perform I/O, mutate global state, configure logging, launch threads, or import heavy modules eagerly at import time.

**Why.** Two failure modes:

**Implicit re-exports break tooling and tests.**

```python
# WRONG — implicit exports
# src/mypackage/__init__.py
from mypackage.core import Foo, Bar
# No __all__. mypy's --no-implicit-reexport rejects this.
# Pyright in strict mode flags any user of Foo/Bar as an unknown import.
```

`from .submodule import *` (the worst form) makes `__all__`
maintenance impossible and lets internal names leak as part of your
public API by accident.

**Side-effect imports cause non-deterministic failures.**

```python
# WRONG — side effects at import time
# src/mypackage/__init__.py
import logging
logging.basicConfig(level=logging.DEBUG)   # contaminates every importing app

requests.get("https://license-check.com/...")   # network at import time

global_cache.populate()   # I/O before the user's code runs
```

The user `import mypackage` and... the application logs change.
Network call goes out. Database connection opens. None of which the
user explicitly asked for. Test isolation breaks (one test's import
side effects leak into the next).

**How.**

```python
# src/mypackage/__init__.py
"""Top-level package exports."""

from mypackage.client import Client
from mypackage.exceptions import APIError, RateLimitError

__all__ = [
    "Client",
    "APIError",
    "RateLimitError",
]
```

For a library that needs to *declare* logging (PY-052), the *only*
acceptable side effect is registering a `NullHandler`:

```python
# src/mypackage/__init__.py
import logging

logging.getLogger(__name__).addHandler(logging.NullHandler())

from mypackage.client import Client
__all__ = ["Client"]
```

**When NOT to apply.** Empty `__init__.py` is fine — and often the
right answer — when the package has no top-level public API and
users import submodules directly (`from mypackage.client import
Client`). The rule says "explicit `__all__` *if* re-exporting";
re-exporting is optional.
