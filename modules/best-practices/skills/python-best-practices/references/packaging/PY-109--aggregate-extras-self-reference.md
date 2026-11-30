---
type: Best-Practice Rule
title: Build aggregate extras by self-reference
description: Build aggregate extras by self-reference (`all = ["your-project[gui,cli]"]`) instead of copying each extra's dependencies.
tags: [dependencies, packaging]
x-bp-when: packaged
---

**What.** An aggregate extra (`all`, `full`) lists the project's own
extras by name, `all = ["your-project[gui,cli]"]`, instead of
repeating their dependencies.

```toml
[project]
name = "your-project"

[project.optional-dependencies]
gui = ["PyQt5"]
cli = ["rich", "click"]
all = ["your-project[gui,cli]"]       # RIGHT — cannot drift

# WRONG — a hand-kept copy
# all = ["PyQt5", "rich", "click"]
```

**Why.** The [packaging guide](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/#self-referential-extras)
notes that a hand-kept copy of each extra's dependencies "can
otherwise fall out of sync after a few years of maintenance and bug
fixes": a version range or a new dependency is added to `cli` and
never to `all`. A self-reference always means "everything in these
extras". The guide lists pip, uv, poetry, hatch, pdm and pipenv as
supporting it. With uv, `uv pip install --dry-run '.[all]'` for a
project with `gui = ["six"]`, `cli = ["idna"]` and
`all = ["selfx[gui,cli]"]` resolved both `six` and `idna`.

**How.** Use the project's own `[project] name` in the reference, and
list every extra the aggregate should cover.

**When NOT to apply.** A project with a single extra, where an
aggregate adds nothing.
