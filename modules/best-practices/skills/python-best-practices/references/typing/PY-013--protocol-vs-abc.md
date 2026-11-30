---
type: Best-Practice Rule
title: "`Protocol` for structural interfaces; `abc.ABC` for enforced hierarchy"
description: "`Protocol` for structural interfaces (duck typing with type safety); `abc.ABC` only when enforced inheritance is required."
tags: [typing]
---

**What.** Two ways to declare an interface in Python:

| Mechanism | When |
|---|---|
| `typing.Protocol` | Structural / duck-typed interface. Any class with matching methods satisfies it, no inheritance required. |
| `abc.ABC` + `@abstractmethod` | Nominal interface. Subclasses must explicitly inherit. `isinstance()` checks work at runtime. |

```python
# Protocol — structural
from typing import Protocol

class Drawable(Protocol):
    def draw(self) -> None: ...

def render(obj: Drawable) -> None:
    obj.draw()       # Accepts any class with a .draw() method

# ABC — nominal
from abc import ABC, abstractmethod

class Transport(ABC):
    @abstractmethod
    def send(self, data: bytes) -> None: ...

class HTTPTransport(Transport):
    def send(self, data: bytes) -> None:
        ...
```

**Why.** Pick based on whether your interface is descriptive (any
fitting shape works) or prescriptive (must explicitly opt in):

1. **Protocol fits ecosystem code.** When a function accepts "anything that has a `.read()` method" (the file-like protocol), Protocol declares that without requiring third-party code to inherit from your base class. ABC would force `requests.Response` and `io.BytesIO` to both inherit a common ancestor, which they can't.
2. **ABC enforces opt-in.** When you want subclasses to *know* they're implementing the interface (so they can't accidentally satisfy it via duck-type collision), ABC makes the inheritance explicit. `class HTTPTransport(Transport)` is a declaration of intent.
3. **`isinstance()` semantics differ.** `isinstance(obj, MyProtocol)` requires `@runtime_checkable` and only checks method *existence* (not signatures or types). `isinstance(obj, MyABC)` is a real subclass check.

**How.** A practical rule of thumb:

- Use `Protocol` when **you don't own the implementations** (file-likes, callables, third-party types).
- Use `ABC` when **you own the hierarchy** and want explicit declaration (plugin systems, framework base classes).

```python
# Protocol for ecosystem-shaped types
class SupportsClose(Protocol):
    def close(self) -> None: ...

def cleanup(resources: list[SupportsClose]) -> None:
    for r in resources:
        r.close()

# ABC for plugin / framework base
class Plugin(ABC):
    name: str

    @abstractmethod
    def setup(self, app: App) -> None: ...

    @abstractmethod
    def teardown(self) -> None: ...

class MetricsPlugin(Plugin):
    name = "metrics"
    def setup(self, app: App) -> None: ...
    def teardown(self) -> None: ...
```

**When NOT to apply.** Don't reach for either when a plain function
signature works. If you have one place that takes one parameter,
just annotate the type. Interface abstractions earn their place when
you have multiple implementations or genuine plugin extensibility —
not for every shape that appears once.
