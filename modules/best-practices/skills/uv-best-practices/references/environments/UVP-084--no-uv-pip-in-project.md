---
type: Best-Practice Rule
title: Do not `uv pip install` into a project environment
description: "Do not `uv pip install` into a project environment: `uv sync` removes the package but `uv run` keeps it, so the drift hides. Use `uv add`, a group, or `uv run --with`."
tags: [dependencies, reproducibility]
---

**What.** In a uv project (a `pyproject.toml` with `uv.lock`), add
packages with `uv add`, a dependency group, or a one-off `uv run --with`
/ `uvx` — not with `uv pip install` into `.venv`.

**Why.** The docs say "It is _not_ recommended to modify the project
environment manually, e.g., with `uv pip install`"
([project layout docs](https://docs.astral.sh/uv/concepts/projects/layout/#the-project-environment)).
The package is not in `uv.lock`, so it is invisible to every other
machine, and it vanishes unevenly: `uv sync` is exact by default and
removes packages "not selected for installation"
([sync docs](https://docs.astral.sh/uv/concepts/projects/sync/#handling-of-extraneous-packages)),
while `uv run` "does not remove extraneous packages"
([projects guide](https://docs.astral.sh/uv/guides/projects/#running-commands)).
In uv 0.13.7, `six` installed with `uv pip install` was still importable
under `uv run` but gone after the next `uv sync` — so code works on the
machine that ran the install and fails in CI.

**How.**

```bash
uv add six                          # runtime dependency, locked
uv add --dev ipdb                   # dev-only tool, locked
uv run --with rich python report.py # one-off, never touches .venv
```

**When NOT to apply.** Environments that are not uv projects (a plain
venv managed with `uv venv` + `uv pip`). Inside a project, a quick
throwaway experiment is fine if you accept that the next `uv sync`
removes it.
