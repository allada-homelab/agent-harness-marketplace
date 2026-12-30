---
type: Best-Practice Rule
title: "Turn on ty's off-by-default rules one by one; don't use `all = \"error\"`"
description: "Run ty beside basedpyright and turn on eleven of its off-by-default rules as `error`, among them `division-by-zero`, `non-exhaustive-match` and `possibly-missing-attribute`; leave the `unsound-*` rules, `truthiness-test-of-none-union` and `missing-direct-dependency` off. Never `all = \"error\"`; for a package that cannot be installed use `allowed-unresolved-imports`, not `import-not-found = \"ignore\"`."
tags: [typing, configuration]
x-bp-when: ty
x-bp-requires: ty>=1.5
---

**What.** Run ty beside basedpyright (PY-011), not instead of it. Keep
ty's default rules, and turn on the eleven rules below that ty leaves
off. Don't set `all = "error"`.

**Why.** Of the 164 rules in ty 1.5.0, 21 are off by default. Some of
those find code that crashes and that neither basedpyright nor ruff
reports. Others mostly report code that works, so `all = "error"` buries
the faults. ty has no strict mode, and its docs advise against turning on
everything.
Source: https://docs.astral.sh/ty/coming-from-mypy-or-pyright/
> To enable all ty rules at once with the `error` severity, you can
> simply use `--error=all`, but we wouldn't recommend it.

ty does not replace basedpyright: it has no rule for a missing
annotation, for example. The same page says that several checks of mypy
and pyright are not in ty yet.

**How.** This is the full recommended list. It ran on ty 1.5.0 with no
error or warning, and was tried on ten real projects.

```toml
[tool.ty.rules]
# Off by default. Some overlap with basedpyright; keep them all where ty
# runs alone, such as in the editor or a commit hook.
missing-type-argument = "error"
redundant-condition-strict = "error"
blanket-ignore-comment = "error"
possibly-missing-attribute = "error"
possibly-unresolved-reference = "error"
possibly-missing-import = "error"
disjoint-cast = "error"
dynamic-function-decorator-return = "error"
# Neither basedpyright nor ruff reports it: an integer that is, or can be, 0.
division-by-zero = "error"
# A match that misses a case, and an enum whose name does not fit, so it cannot be pickled.
mismatched-enum-name = "error"
non-exhaustive-match = "error"
```

What each one finds, and whether basedpyright 1.40.2 reports the same
example:

| Rule | Fault | basedpyright |
|---|---|---|
| `missing-type-argument` | `def user_ids() -> list:`. The items have an unknown type, so a wrong use of them is not reported. | yes |
| `redundant-condition-strict` | A condition that is always true or false: `data[0] != b"\x1e"` on `bytes`, or an `elif` that tests the last value of a `Literal`, where a value added later falls through without an error. | the first, not the `elif` |
| `blanket-ignore-comment` | `# ty: ignore` without a rule name hides every error on its line (PY-016). | no |
| `possibly-missing-attribute` | `A.c`, where the class sets `c` only inside an `if`: `AttributeError`. | no |
| `possibly-unresolved-reference` | A name set only inside a loop or an `if`, then read after it: `NameError`, or `UnboundLocalError` in a function. | yes |
| `possibly-missing-import` | `from m import a`, where `m` sets `a` only inside an `if`: `ImportError`. | no |
| `disjoint-cast` | `cast(str, value)` on an `int`. | only in `"recommended"` |
| `dynamic-function-decorator-return` | A decorator without types turns the function into `Unknown`, so ty no longer checks its calls. | reports the decorator, if it is your code |
| `division-by-zero` | `total / n`, where `n = 0` and the loop never raises it: `ZeroDivisionError`. | no |
| `mismatched-enum-name` | `Shade = Enum("Shadow", "RED BLUE")`: pickling a member raises `PicklingError`. | no |
| `non-exhaustive-match` | A `match` that has no `case` for a new enum member does nothing for it (PY-118). | yes |

`division-by-zero` has a weak side, and is off by default because of its
false positives. ty does not see that a method raises the counter, so it
reports this correct code, also with an `await` in between:

```python
self.n = 0
self.fill()          # sets self.n
return 1 / self.n    # reported, but not a fault
```

Let the method return the count and divide by that, or write
`# ty: ignore[division-by-zero]` on the line. The rule is quiet on a
counter that the loop itself raises, and it does not see a float `0.0`.

Two rules also report code that works. For `non-exhaustive-match`, write
`case _: pass` where the other cases don't matter, and make the last
guarded `case` a plain `case _:`, since ty does not add up guards such as
`n >= 0` and `n < 0`. For `redundant-condition-strict`, end an
`if`/`elif` chain with `else: assert_never(x)` (PY-118).

Leave these off:

| Rule | What it reports | Why not |
|---|---|---|
| `truthiness-test-of-none-union` | `if not limit:` on an `int \| None` | Finds a real mistake when `0` or `""` is a valid value, but most such tests mean "none or empty" on purpose. |
| `unsound-return`, `unsound-assignment`, `unsound-yield` | A value of type `Any` that gets a type at a `return`, `yield` or annotated name | Reports the usual way to give a type to JSON, regex and `getattr` results. ty's docs do suggest `unsound-return` for a stricter setup. |
| `missing-override-decorator` | An override without `@override` | basedpyright's `"recommended"` reports it (`reportImplicitOverride`). Turn it on if you follow PY-119 and nothing else checks it. |
| `missing-direct-dependency` | An import of a package that the project does not declare | A preview rule. It needs `project-manager.project = "uv"`, and uv may then update the lockfile. |
| `mismatched-namedtuple-name`, `mismatched-sentinel-name` | A name that differs from the variable | basedpyright or ruff (`UP014`) reports the same line. |
| `invalid-legacy-positional-parameter` | `def f(x, __y)` | Old syntax, and basedpyright reports it. |
| `unsupported-dynamic-base` | `type("D", (base,), {})` | A limit of ty, not a fault in the code. |

Three more settings:

- **Warnings fail the run already.** `ty check` exits 1 on a warning, so
  `error-on-warning = true` adds nothing.
- **A package that cannot be installed** goes in
  `allowed-unresolved-imports`. `import-not-found = "ignore"` hides every
  missing import, typos included.

  ```toml
  [tool.ty.analysis]
  allowed-unresolved-imports = ["vendor_sdk.**"]
  ```

- **Require `ty>=1.5`** in the dev group and lock it.
  `non-exhaustive-match` is new in 1.5.0; ty 1.4.0 reports it as an
  unknown rule and exits 1. A minor release of ty may bring new errors,
  so upgrade on purpose, and look at the rules that are off again then.

Try a rule on your code before you add it, and read the reports:

```bash
uv run ty check --error unsound-return --output-format concise
```

**When NOT to apply.** A project that does not run ty: `basedpyright`
alone is enough to start with (PY-011). On a ty older than 1.5, leave out
`non-exhaustive-match`. Turn `division-by-zero` off where most of its
reports are counters that a method raises.
