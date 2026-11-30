---
type: Best-Practice Rule
title: "`uv init --lib` for libraries, bare `uv init` for apps (packaged since 0.12.0); `--no-package` for a flat layout"
description: "`uv init --lib` for libraries, bare `uv init` for apps (packaged since 0.12.0); `--no-package` for a flat layout."
tags: [packaging]
x-bp-requires: uv>=0.12.0
---

**What.** Pick the layout intentionally:

| Command | Layout | Build system | Project install |
|---|---|---|---|
| `uv init` | `src/` | `uv_build` | editable install + `[project.scripts]` entry (since uv 0.12.0; flat and uninstalled before) |
| `uv init --app` | `src/` | `uv_build` | same as bare `uv init` |
| `uv init --no-package` | flat (`main.py`) | none | project is *not* installed into the venv |
| `uv init --lib` | `src/` | `uv_build` | editable install of the project (adds `py.typed`) |
| `uv init --package` | `src/` | `uv_build` | editable install (same as bare `uv init`) |

The mode you want depends on whether your project is *consumed*
(library: yes, app: no) and whether you need to `import myapp`
inside the project itself (almost always yes for libraries, often
yes for apps too).

**Why.** Three failure modes from picking wrong:

1. **`import myapp` fails in tests.** If you ran `uv init --no-package` (or bare `uv init` before uv 0.12.0), there's no build system and uv doesn't install the project. Tests that do `from myapp import x` fail with `ModuleNotFoundError`. The fix is either `--package` mode or adding `[build-system]` and `tool.uv.package = true` by hand.
2. **`uv build` produces nothing.** Without `[build-system]`, you can't build a wheel. If you ever want to publish, you have to retrofit the build-system table, which means choosing a backend without thinking about it.
3. **Accidental imports from project root.** A flat layout means `myapp/` is at the repo root next to `tests/`. When you run pytest from the repo root, Python finds the *source tree* `myapp/` ahead of any installed version — meaning `__init__.py`'s side effects and import order behave differently in dev vs. in production. The `src/` layout (`src/myapp/`) forces tests to import the *installed* version, matching production.

**How.**

```bash
# library — most common for things you'll publish
uv init --lib mylib
# creates:
#   mylib/
#     pyproject.toml      # has [build-system] = uv_build (UVP-029)
#     src/mylib/__init__.py
#     src/mylib/py.typed
#     README.md
#     .python-version

# app — services, CLIs you won't publish (uv >= 0.12.0)
uv init myapp
# creates:
#   myapp/
#     pyproject.toml      # [build-system] = uv_build; [project.scripts] myapp = "myapp:main"
#     src/myapp/__init__.py
#     README.md
#     .python-version
```

For an app that will never be imported or installed (no build
system, project not installed into the venv), opt out explicitly:

```bash
uv init --no-package myapp   # flat: main.py at repo root
```

**When NOT to apply.** Single-file scripts that never grow into a
package — those don't need `uv init` at all; use `uv run --script
file.py` with inline metadata (PEP 723).
