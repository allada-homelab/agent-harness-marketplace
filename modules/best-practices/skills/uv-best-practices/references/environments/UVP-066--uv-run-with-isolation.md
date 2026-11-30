---
type: Best-Practice Rule
title: "`uv run --with` builds an ephemeral overlay; add `--no-project --isolated` for true isolation"
description: "`uv run --with` layers an ephemeral overlay that still sees the project; use `--no-project --isolated` or `uvx` for true isolation."
tags: [dependencies, reproducibility]
---

**What.** Since uv 0.8.0, `uv run --with <pkg>` layers an *ephemeral*
environment on top of the project venv rather than mutating it. The
overlay still sees the project's packages. `--isolated` alone does not
change that: it builds a fresh env but still installs the project and
its deps into it. To run a tool with zero project bleed-through, use
`uv run --no-project --isolated --with <pkg>`, or `uvx <pkg>` (tool envs
never include the project; `uvx --isolated` only ignores
already-installed tools).

**Why.** Before 0.8.0, `uv run --with black` installed into the shared
project cache, so two concurrent CI jobs requesting different `black`
versions could race and one would pick up the wrong one. The ephemeral
layering removes that hazard. The flip side: users who expect `--with` to
produce a *clean* environment are surprised when `import project_pkg`
still works — that's what `--no-project --isolated` is for.

**How.**

```bash
uv run --with black black .              # overlay; project still importable
uv run --no-project --isolated --with black black .   # project packages NOT visible
uvx black .                                          # tool env, no project packages
```

**When NOT to apply.** When the tool legitimately needs to import the
project (a formatter that reads your project's config) — add it to
`[dependency-groups]` (UVP-040) instead of `--with`.
