---
type: Best-Practice Rule
title: Default to `pyright` (or `basedpyright`) for new projects
description: Default to `basedpyright` or `pyright` for new projects (run inside the project env via `uv run basedpyright`, never isolated `uvx`); stay on `mypy` 2.x for established codebases unless conformance gaps block you; evaluate `pyrefly` 1.0 when mypy plugins aren't needed; run `ty` beside basedpyright, not instead of it (PY-133).
tags: [typing]
---

**What.** For greenfield projects in 2026, prefer
[pyright](https://microsoft.github.io/pyright/) (or
[basedpyright](https://github.com/DetachHead/basedpyright), the pip-installable
fork with stricter defaults). For projects already on `mypy`, stay
unless concrete conformance gaps block you.

Two fast new checkers have landed. **pyrefly** (Meta) reached a stable
**1.0** on 2026-05-12 and is, per its README, 15× faster than mypy and
pyright on PyTorch. It is a legitimate option to evaluate for new
projects that don't need mypy plugins. Astral's **ty** is stable since
[1.0](https://github.com/astral-sh/ty/releases/tag/1.0.0) (2026-12-01).
It has no plugin API: Astral closed "Reimplement popular Mypy Plugins" as
not planned ([ty#291](https://github.com/astral-sh/ty/issues/291)) and
builds support per library instead. Pydantic, attrs and pytest have it.
[Django](https://docs.astral.sh/ty/features/third-party/django/) does
too, with `django-stubs`, but not yet for reverse relations or the field
names in a query. SQLAlchemy has none.

The recommendation holds: pyright/basedpyright by default, mypy for
plugin-dependent stacks. Run ty beside basedpyright, not instead of it: it
finds faults that basedpyright does not report, and its docs say that
several checks of mypy and pyright are not in ty yet. PY-133 has the
rules to turn on.

**Why.** Two factors:

1. **Typing-spec conformance.** Pyright 1.1.414 passes 137 of the 146 files of the [typing-spec conformance suite](https://github.com/python/typing/blob/8e4590e/conformance/results/results.html), mypy 2.4.0 passes 83 (ty 1.0.0: 137, pyrefly 1.5.0: 145). Concretely: recent additions like `TypeVar` defaults (PEP 696), `ParamSpec` (PEP 612), variadic generics (PEP 646) work in pyright before mypy.
2. **Speed.** Pyright is written in TypeScript and runs incrementally; it's notably faster than mypy on large codebases. (`mypyc`-compiled mypy 2.4 has closed some of this gap, but pyright still leads on cold runs.)

Why not just always pyright? Two real constraints:

- **Mypy plugins** (Django, SQLAlchemy ORM, attrs) — there's no pyright equivalent for many of these. Projects depending on them stay on mypy.
- **Switching cost.** Existing mypy configs and `# type: ignore[code]` comments are mypy-specific; pyright uses different error codes. Migration is a real project, not a flag flip.

**How.**

```toml
# pyproject.toml — basedpyright (recommended preset per PY-092; plain pyright uses [tool.pyright] + "strict")
[tool.basedpyright]
typeCheckingMode = "recommended"
pythonVersion = "3.11"
include = ["src", "tests"]
exclude = ["**/node_modules", "**/__pycache__"]
```

```toml
# pyproject.toml — mypy strict
[tool.mypy]
python_version = "3.11"
strict = true
warn_unused_configs = true
exclude = ["build/", "dist/"]

# Per-module overrides
[[tool.mypy.overrides]]
module = ["legacy_module.*"]
ignore_errors = true
```

In CI (always run the checker inside the project's synced environment so it sees installed dependencies and stubs — not `uvx`):

```yaml
# basedpyright (installed in [dependency-groups] dev)
- run: uv run basedpyright src/

# or mypy
- run: uv run mypy src/
```

**When NOT to apply.** When your stack depends on plugins only mypy
ships (Django models, SQLAlchemy 1.x mapped attributes, attrs
mixins). Audit `[tool.mypy] plugins = [...]` before switching.
