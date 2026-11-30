---
type: Best-Practice Rule
title: Default to `pyright` (or `basedpyright`) for new projects
description: Default to `basedpyright` or `pyright` for new projects (run inside the project env via `uv run basedpyright`, never isolated `uvx`); stay on `mypy` 2.x for established codebases unless conformance gaps block you; evaluate `pyrefly` 1.0 or `ty` when mypy plugins aren't needed.
tags: [typing]
---

**What.** For greenfield projects in 2026, prefer
[pyright](https://microsoft.github.io/pyright/) (or
[basedpyright](https://github.com/DetachHead/basedpyright), the pip-installable
fork with stricter defaults). For projects already on `mypy`, stay
unless concrete conformance gaps block you.

Two fast new checkers have landed. **pyrefly** (Meta) reached a stable
**1.0** on 2026-05-12 — 87.8% on the typing-spec conformance suite
(pyright 97.8%, mypy 58.3%, ty 53.2%; [pyrefly's comparison, 2026-03-10](https://pyrefly.org/blog/typing-conformance-comparison/))
and, per its README, 15× faster than mypy and pyright on PyTorch — and is
a legitimate option to evaluate for new projects that don't need mypy
plugins. Astral's `ty` is still in beta (0.0.x) with lower conformance and
no plugin API: Astral closed "Reimplement popular Mypy Plugins" as not
planned and tracks dedicated support per library instead
([ty#291](https://github.com/astral-sh/ty/issues/291), [ty#1018](https://github.com/astral-sh/ty/issues/1018)
for Django), so projects relying on the Django, SQLAlchemy, or attrs mypy
plugins cannot move yet. So the recommendation
holds — pyright/basedpyright by default, mypy for plugin-dependent stacks
— with pyrefly now the speed-focused alternative worth a look.

**Why.** Two factors:

1. **Typing-spec conformance.** Pyright passes 97.8% of the typing-spec conformance suite; mypy 58.3%. Concretely: recent additions like `TypeVar` defaults (PEP 696), `ParamSpec` (PEP 612), variadic generics (PEP 646) work in pyright before mypy.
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
