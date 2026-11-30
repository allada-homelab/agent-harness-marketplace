---
type: Best-Practice Rule
title: Dev tools go in `[dependency-groups]`, never `[project.dependencies]`
description: Dev, test and docs tools go in `[dependency-groups]` (PEP 735; `pip install --group` on pip 25.1+, `uv sync`), never `[project.dependencies]`; `[project.optional-dependencies]` is only for optional runtime features consumers install as extras.
tags: [dependencies, packaging]
---

**What.** `[project.dependencies]` is what end users get when they
`pip install my-package`. Dev, test and docs tools (pytest, mypy,
ruff, mkdocs) go in `[dependency-groups]` (PEP 735), in every
project, uv or not. Keep `[project.optional-dependencies]` for
optional *runtime* features that consumers install as extras
(`my-package[gui]`). Never put dev tools in `[project.dependencies]`.

```toml
# RIGHT
[project]
dependencies = [
  "httpx>=0.27",          # runtime — installed for users
  "pydantic>=2",
]

[project.optional-dependencies]
gui = ["PyQt5"]           # optional runtime feature: my-package[gui]

[dependency-groups]
dev = ["pytest>=8", "mypy>=1.10", "ruff"]
docs = ["mkdocs", "mkdocs-material"]

# WRONG
[project]
dependencies = [
  "httpx>=0.27",
  "pytest>=8",            # gets installed for every user!
  "mypy>=1.10",
]

# ALSO WRONG — dev tools published as an extra
[project.optional-dependencies]
dev = ["pytest>=8", "mypy>=1.10", "ruff"]
```

**Why.** Three failure modes:

1. **Dependency tree explosion.** Your library is supposed to be lightweight. Putting pytest in `[project.dependencies]` means every user who `pip install my-package` also installs pytest, pluggy, iniconfig and pytest's other transitive deps — dozens of packages they didn't ask for. In large dependency trees this causes version conflicts.
2. **Confusing "what does this library need?"** A user reading your library's dependencies should see runtime deps. If they see pytest, they might assume you use it at runtime. The mistake leaks into how downstream consumers reason about your package.
3. **A `dev` extra is published.** Extras are written into the built metadata (`Provides-Extra`), so `my-package[dev]` becomes part of your public interface. The [dependency groups spec](https://packaging.python.org/en/latest/specifications/dependency-groups/) defines groups as requirements stored in `pyproject.toml` that are "not included in project metadata when it is built", and names linting and testing as their use case. A wheel built from a project with only a `dev` group had no `Requires-Dist` line at all.

**How.** pytest's [good practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html)
use this shape:

```toml
[dependency-groups]
dev = ["pytest"]
```

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e . --group dev      # pip 25.1+
pytest
```

`pip install --group` needs pip 25.1 or newer. pip 25.1 itself does
not start on Python 3.15 (`AttributeError: module 'typing' has no
attribute 'no_type_check_decorator'`); upgrade pip in the venv first
(`python -m pip install -U pip`; pip 26.3 installed a group on
3.15.2). uv projects use `uv sync` and `uv run`, which install the
`dev` group by default (see UVP-001 in `uv-best-practices`).

A group can include another:

```toml
[dependency-groups]
test = ["pytest>=8", "pytest-cov"]
dev = [{include-group = "test"}, "mypy>=1.10", "ruff"]
```

Don't give a group the same name as an extra. The spec advises
users against it and lets tools treat the match as an error.

**When NOT to apply.** A project whose installers predate PEP 735
(pip older than 25.1 and no uv, hatch or PDM) cannot install groups;
keep the dev tools out of `[project.dependencies]` anyway, and move
them to groups when the tooling is upgraded.
