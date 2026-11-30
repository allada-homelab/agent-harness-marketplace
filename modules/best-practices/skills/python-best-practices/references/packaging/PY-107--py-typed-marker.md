---
type: Best-Practice Rule
title: Typed libraries ship a `py.typed` marker inside the package
description: Typed libraries ship an empty `py.typed` marker inside the import package (beside `__init__.py`) and confirm the wheel contains it — without it type checkers treat the package as untyped.
tags: [typing, packaging]
x-bp-when: packaged
---

**What.** A published library with inline annotations, or with
`.pyi` stubs inside the package, ships an empty `py.typed` file in
its import package directory, beside `__init__.py`. Confirm that the
built wheel contains it.

```text
pyproject.toml
src/
  my_great_package/
    __init__.py
    stuff.py
    py.typed        # empty marker
```

**Why.** The [typing guide for libraries](https://typing.python.org/en/latest/guides/libraries.html#marking-a-package-as-providing-type-information)
says that, as PEP 561 specifies, tools will not treat a package as
providing type information unless it includes the `py.typed` marker,
and that the marker belongs inside the package, along with
`__init__.py`. Without it, the annotations are thrown away for every
user. With mypy 2.4.1 against an installed, annotated package with no
marker:

```text
use.py:1: error: Skipping analyzing "tpkg": module is installed, but missing library stubs or py.typed marker  [import-untyped]
use.py:2: note: Revealed type is "Any"
```

After adding an empty `src/tpkg/py.typed` and reinstalling, the
same `reveal_type` showed `"int"` and mypy reported no issues.

**How.**

```bash
touch src/my_great_package/py.typed
uv build --wheel
unzip -l dist/*.whl | grep py.typed      # must list my_great_package/py.typed
```

hatchling 1.33 included the file in the wheel with no extra config.
With other backends, check the wheel listing above.

**When NOT to apply.**

1. **The public interface is not annotated yet.** The guide advises making the library's interface fully annotated before you add the marker. Finish the annotations first.
2. **A stub-only package** (`<name>-stubs`). The guide says the marker is not necessary there.
