---
type: Best-Practice Rule
title: Configure strict mode
description: Configure strict mode in `pyproject.toml` (`[tool.mypy] strict = true`, `[tool.pyright] typeCheckingMode = "strict"`, or basedpyright `"recommended"` per PY-092).
tags: [typing, configuration]
---

**What.** Both mypy and pyright support a strict mode that enables
all checks by default. Turn it on in `pyproject.toml`:

```toml
# mypy
[tool.mypy]
strict = true

# pyright / basedpyright
[tool.pyright]
typeCheckingMode = "strict"
```

On basedpyright, `"strict"` is weaker than its default `"recommended"`;
see PY-092. ty has no strict mode; PY-133 has the rules to turn on.

For a more granular approach, mypy's `strict` flag is equivalent to
(the list `mypy --help` prints under `--strict`):

```toml
[tool.mypy]
disallow_any_generics = true
disallow_subclassing_any = true
disallow_untyped_calls = true
disallow_untyped_defs = true
disallow_incomplete_defs = true
check_untyped_defs = true
disallow_untyped_decorators = true
warn_redundant_casts = true
warn_unused_ignores = true
warn_return_any = true
no_implicit_reexport = true
strict_equality = true
extra_checks = true
```

`no_implicit_optional` isn't on that list because it has been mypy's
default since 0.990. `warn_unused_configs` isn't on it either. Set it
yourself so a typo'd override `module` pattern gets reported.

**Why.** Untyped Python is harder to refactor safely than typed
Python, and strict mode is the difference between "we have type
hints" and "type hints actually prevent bugs."

Three behaviors strict mode catches that loose mode silently
accepts:

1. **`disallow_untyped_defs`** — every function must have annotations. Loose mode treats `def foo(x):` as `def foo(x: Any) -> Any:`, which makes type errors invisible inside `foo`.
2. **`warn_unused_ignores`** — `# type: ignore[error-code]` on a line that no longer has that error fails the type check. Otherwise, ignores accumulate forever, masking new errors.
3. **`no_implicit_reexport`** — `from mymod import X` doesn't make `X` part of `mypackage`'s public API unless explicitly re-exported (via `__all__` or `from mymod import X as X`). Loose mode treats every import as re-exported, making the public API ambiguous.

**How.** Adopt strict mode incrementally on an existing codebase:

```toml
# Start: strict on by default, loose on legacy modules
[tool.mypy]
strict = true

[[tool.mypy.overrides]]
module = ["mypackage.legacy.*"]
# `strict` is global-only: `strict = false` here is silently ignored
disallow_untyped_defs = false
disallow_incomplete_defs = false
disallow_untyped_calls = false
check_untyped_defs = false

[[tool.mypy.overrides]]
module = ["untyped_lib.*"]
ignore_missing_imports = true
```

Then narrow the legacy override list over time as you add types
to those modules.

**When NOT to apply.** Brand-new exploratory scripts where you
genuinely don't know the types yet. Strict mode lights up the file
red and slows iteration. Promote to strict once the design is
settled.
