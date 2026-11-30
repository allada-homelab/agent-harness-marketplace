---
type: Best-Practice Rule
title: "Use modern syntax: `X | Y`, `list[X]`, `Self`"
description: "Use modern 3.11+ syntax: `X | Y` (PEP 604), `list[str]` / `dict[str, int]` (PEP 585), `collections.abc.Callable`/`Sequence`, `Self` (PEP 673). No `Union`/`Optional`, `typing.List`, `typing.Text`; ruff `UP006`/`UP007`/`UP045`/`UP035`/`UP019` enforce it."
tags: [typing, compatibility]
---

**What.** Three syntactic upgrades available on modern Python:

| Old form (typing module) | New form | Available since |
|---|---|---|
| `Union[X, Y]` | `X \| Y` | 3.10 ([PEP 604](https://peps.python.org/pep-0604/)) |
| `Optional[X]` | `X \| None` | 3.10 |
| `typing.List[str]` | `list[str]` | 3.9 ([PEP 585](https://peps.python.org/pep-0585/)) |
| `typing.Dict[K, V]` | `dict[K, V]` | 3.9 |
| `typing.Type[X]` | `type[X]` | 3.9 |
| `-> "Builder"` (forward ref) | `-> Self` | 3.11 ([PEP 673](https://peps.python.org/pep-0673/)) |
| `typing.Callable`, `Iterable`, `Mapping`, `Sequence`, `Hashable`, `Sized`, ... | the same name from `collections.abc` | 3.9 |
| `typing.Text` | `str` | 3.0 |
| `typing.ByteString` | `collections.abc.Buffer`, or a union such as `bytes \| bytearray \| memoryview` | 3.12 for `Buffer` (`typing_extensions` earlier) |

All of these are built in on every supported Python (3.11+). Legacy
codebases still stuck on EOL 3.9/3.10 need `from __future__ import
annotations` for `X | Y` and `from typing_extensions import Self`.

Most of the old forms fail silently. The [`typing`
docs](https://docs.python.org/3/library/typing.html#deprecated-aliases)
say no deprecation warning is issued for the redundant aliases, and on
Python 3.15.2 `python -W error -c "from typing import Callable"` (also
`Text`, `List`, `Optional`) imports cleanly. Only a linter or type
checker catches them. `typing.ByteString` is the exception. Importing
it on 3.15.2 raises `DeprecationWarning: 'typing.ByteString' and
'collections.abc.ByteString' are deprecated and slated for removal in
Python 3.17`.

**Why.** Three reasons:

1. **Consistency.** A codebase mixing `Optional[X]` and `X | None` signals it grew across different Python versions with no consistent migration — and readers can't tell which form is "current style." Ruff flags each old form automatically: `UP007` (`Union`), `UP045` (`Optional`), `UP006` (`List`, `Dict`, `Type`), `UP035` (imports that belong in `collections.abc` or are builtins) and `UP019` (`Text`).
2. **Forward refs become real types.** `def make_child(self) -> "Builder": ...` is a string until evaluated; tools and IDEs sometimes get it wrong. `Self` (PEP 673) is a real type that does the right thing in subclasses without forward refs.
3. **`typing` module gets lighter.** `from typing import List, Dict, Optional, Union` was a Python idiom for a decade. None of those imports are needed on modern Python; dropping them shrinks every file's import block.

**How.**

```python
# 3.11+ — direct syntax
from typing import Self

def fetch(url: str, headers: dict[str, str] | None = None) -> list[Item]:
    ...

class Builder:
    def with_name(self, name: str) -> Self:
        self._name = name
        return self
```

**When NOT to apply.** Two narrow cases:

1. **Legacy codebases forced onto EOL Python < 3.10.** `Optional` and `Union` are still required unless `from __future__ import annotations` is active.
2. **Code that uses annotations at runtime via `typing.get_type_hints()`** (FastAPI, Pydantic) — the new syntax mostly works, but a few edge cases (string-quoted union literals as type aliases) can break introspection. Test before bulk-migrating.

For everything else, modern syntax. Set `target-version = "py311"`
(or your floor) in `[tool.ruff]` and let `UP006`/`UP007`/`UP045`/`UP035`/`UP019`
enforce it (ruff 0.17.3 reports all five on the old forms).
