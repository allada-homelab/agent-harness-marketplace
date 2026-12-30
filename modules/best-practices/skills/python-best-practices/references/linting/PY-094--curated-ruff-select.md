---
type: Best-Practice Rule
title: Curate ruff's `select`; don't use `select = ["ALL"]` or `preview = true` in long-lived projects
description: "Curate one explicit ruff `select` list: the PY-021 families plus rules that find faults (`ASYNC`, `DTZ`, `PLE`, `FAST003`, `PLW1510` and other single codes), not whole style groups (`TRY`, `G`, `BLE`, `ERA`, `N`, `C90`, `PLW`); ignore `S603`, keep `B008`. Never `ALL` or `preview = true` in long-lived projects; if one preview rule is needed, scope preview to `[tool.ruff.lint]` and set `explicit-preview-rules`."
tags: [linting, configuration, reproducibility]
x-bp-when: ruff
---

**What.** Keep an explicit list of ruff rules, and grow it on purpose:
run a candidate, read what it reports, and add it when the reports are
faults. Take a whole family when most of its rules find faults, and
single codes when only a few do. Don't select `ALL`, and keep `preview`
off, in any project that is pinned, tagged, or expected to stay green
across ruff upgrades.

**Why.** The ruff docs put it directly: "Enabling `ALL` will
implicitly enable new rules whenever you upgrade." A routine
dev-dependency bump then fails CI on code nobody touched, and the fix
is a scramble of ignores rather than a decision. `preview = true` has
the same effect for rules and formatter styles that are still
changing.

A whole family can be as noisy as `ALL`. The list below was measured on
ten real projects: the style families left out of it gave many reports
and almost no faults, and `PLW1510` alone found most of the real ones.

**How.** This is the full recommended list. It ran on ruff 0.17.8 with
no error or warning. PY-022 has the ignores for `tests/` that go with it.

```toml
[tool.ruff.lint]
select = [
    # The families to start from (PY-021).
    "F", "E", "W", "I", "UP", "B", "SIM", "RUF", "S",
    # Comprehensions, shadowed builtins, pytest style (PY-086), returns, pathlib,
    # annotations and type-only imports (PY-014), unused arguments, print.
    "C4", "A", "PT", "RET", "PTH", "FA", "TC", "ARG", "T20",
    # Missing annotations, for a type checker that does not report them, such as ty.
    "ANN001", "ANN002", "ANN003", "ANN201", "ANN205", "ANN206",
    # Private access, `type: ignore` without a code, implicit concatenation, self/cls names.
    "SLF001", "PGH003", "ISC001", "N804", "N805",
    # A blocking call in an async function stops every other task (PY-041).
    "ASYNC",
    # Faults that the families above miss: the code runs, or fails far from the cause.
    "DTZ", "FAST003", "FURB163", "G101", "LOG001", "LOG014", "PGH004",
    "PIE794", "PIE796", "PLE", "PLR0124", "PLR1708", "PLW0120", "PLW0127",
    "PLW0128", "PLW0133", "PLW0177", "PLW1507", "PLW1508", "PLW1509",
    "PLW1641", "PLW2101", "T100",
    # A command that fails without anyone noticing (PY-131).
    "PLW1510",
]
ignore = [
    "E501",     # line length handled by the formatter
    "RET504",   # unnecessary assignment before return
    "S603",     # reports safe subprocess calls too; S602 still finds shell=True
    "ASYNC109", # a `timeout` parameter on an async function is a normal API
]

[tool.ruff.lint.flake8-bugbear]
# FastAPI reads these defaults itself, so a call there is fine.
extend-immutable-calls = [
    "fastapi.Body", "fastapi.Cookie", "fastapi.Depends", "fastapi.File", "fastapi.Form",
    "fastapi.Header", "fastapi.Path", "fastapi.Query", "fastapi.Security",
]
```

What the single bug finders report:

| Rule | Fault |
|---|---|
| `PLW1510` | `subprocess.run` without `check=`: the command fails and the script goes on. Pass `check=True`. Ruff suggests `check=False`; take that only where the code reads `returncode` or a failure does no harm. |
| `FAST003` | The route has `{thread_id}` but the function has no such parameter. After a rename to `_thread_id`, every call gets a 422. |
| `DTZ` | A date without a time zone, such as `datetime.now()` (PY-073). |
| `PLE` | Errors such as a log call with too few arguments (the line is lost), a bare `raise` outside `except`, or hidden text-direction characters. |
| `G101` | `extra={"name": ...}` in a log call raises `KeyError`. |
| `LOG001`, `LOG014` | A `Logger` made by hand skips the logging config; `exc_info=True` outside `except` logs no traceback (PY-054). |
| `PGH004` | A bare `# noqa` hides every rule on its line. |
| `PLW0133` | `ValueError("bad")` without `raise`. |
| `PLW0177`, `PLR0124`, `PLW0127`, `PLW0128` | `x == float("nan")` is never true; `a == a`; `x = x`; `a, b, a = row`. |
| `PLW0120` | `for ... else` without a `break`: the `else` runs whenever the loop finishes. |
| `PLR1708` | `raise StopIteration` in a generator becomes a `RuntimeError`. |
| `PLW1507`, `PLW1508` | Editing `copy.copy(os.environ)` edits the real environment; `os.getenv("DEBUG", False)` returns a string or a bool. |
| `PLW1509`, `PLW2101` | `preexec_fn` can deadlock with threads; `with threading.Lock():` locks nothing. |
| `PLW1641` | `__eq__` without `__hash__` makes the class unhashable. |
| `PIE794`, `PIE796` | A class field, or an enum value, set twice. |
| `FURB163` | `int(math.log(1000, 10))` is 2; `math.log10` gives 3. |
| `T100` | `breakpoint()` left in. |

Keep `B008` on. It finds `def f(at=datetime.now(UTC))`, where the time is
fixed at import. Some projects ignore it because of FastAPI's
`Depends()`; list such calls in `extend-immutable-calls` instead, and add
those of other frameworks that work this way, such as `"typer.Option"`.

`S603` is off because it reports each `subprocess` call without a shell
that has a variable in its arguments, the safe ones included.
Source: https://docs.astral.sh/ruff/rules/subprocess-without-shell-equals-true/
> Prone to false positives as it is difficult to determine whether the
> passed arguments have been validated

Leave these out as whole groups:

| Group | What it mostly reports | Why not |
|---|---|---|
| `TRY` | Long messages at the `raise`, `logging.error` in an `except`, another error than `TypeError` after a type check | Exception style. `TRY004` is wrong in a pydantic validator, where a `TypeError` does not become a `ValidationError`. |
| `G` | f-strings in log calls (`G004`) | The code works; only `G101` is a fault. |
| `BLE` | `except Exception` that neither re-raises nor logs the traceback | Most catch on purpose and record the error another way. `S110`, `S112` and `E722` find the silent and the bare ones. |
| `ERA` | Comments that look like code | Many are prose. |
| Rest of `N`, `C90` | Names, complex functions | House style and size limits. |
| Rest of `PLW` | `line = line.strip()` in a loop (`PLW2901`), `global` (`PLW0603`) | Usually on purpose. |
| Rest of `PLR`, `PLC` | Magic numbers, size limits, late imports | Style. |
| `PERF`, `FLY`, `ICN`, `TID`, rest of `FURB` and `PIE` | Shorter, faster or tidier ways to write the same | Not faults. |

Some rules in this library name a ruff code that is not in the list:
`G004` (PY-051), `LOG015` (PY-050), `LOG004` (PY-054), `ANN401` (PY-120).
Add the code where the project wants that rule enforced by the linter.

Measure any other candidate before you add it, and read the reports, not
only the counts:

```bash
ruff check --isolated --select PERF,TRY,BLE --statistics .
ruff check --isolated --select PERF401 .      # then read them
```

Let ruff report formatter conflicts rather than keeping a hand-written
list: `ruff format` warns when a selected rule may conflict with it.
Selecting `ISC`, `Q`, and `COM812` together warns about **`COM812` only**
(`ISC001` no longer needs the blanket ignore older guides recommend; `Q`
duplicates what the formatter already enforces). For inline CI annotations,
set `RUFF_OUTPUT_FORMAT=github` in the job environment; pre-commit's
`ruff check` picks it up with no hook change.

**When NOT to apply.** Throwaway or exploratory repos, where trying
`ALL` with a long `ignore` list is a quick way to discover which
families exist. Also a project that pins ruff exactly and reviews
every upgrade, where `ALL` can't drift without a PR. Even then, add
the useful families to the explicit `select` list once they are known.
The ruff docs say to "Prefer `lint.select` over `lint.extend-select`
to make your rule set explicit"
([Rule selection](https://docs.astral.sh/ruff/linter/#rule-selection)).

A project that needs one preview rule sets `preview = true` under
`[tool.ruff.lint]` only. A top-level `[tool.ruff] preview = true` also
turns on preview formatter style; on ruff 0.17.3 the lint-scoped form
left `formatter.preview = disabled`. Also set
`explicit-preview-rules = true`, so a prefix in `select` does not pull
in every matching preview rule: on 0.17.3, `select = ["E"]` under
preview enabled 59 rules, and 18 (the stable set) with
`explicit-preview-rules`. Then select the preview rule by its exact
code, and pin ruff exactly
([Preview](https://docs.astral.sh/ruff/preview/)). The docs also say
that in preview, deprecated rules are disabled, and selecting one
explicitly is an error.
