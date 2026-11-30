---
type: Best-Practice Rule
title: Curate ruff's `select`; don't use `select = ["ALL"]` or `preview = true` in long-lived projects
description: Curate one explicit ruff `select` list (measure each family with `--statistics` first; prefer `select` over `extend-select`); never `ALL` or `preview = true` in long-lived projects. If one preview rule is needed, scope preview to `[tool.ruff.lint]` and set `explicit-preview-rules`.
tags: [linting, configuration, reproducibility]
x-bp-when: ruff
---

**What.** Keep an explicit list of ruff rule families, and grow it on
purpose by measuring each candidate family's violation count first.
Don't select `ALL`, and keep `preview` off, in any project that is
pinned, tagged, or expected to stay green across ruff upgrades.

**Why.** The ruff docs put it directly: "Enabling `ALL` will
implicitly enable new rules whenever you upgrade." A routine
dev-dependency bump then fails CI on code nobody touched, and the fix
is a scramble of ignores rather than a decision. `preview = true` has
the same effect for rules and formatter styles that are still
changing. Measuring before adding replaces guesswork. Across the extra
families below, a 29-file LangGraph example repo had 6 findings in
total, while `D` had 167 and `ANN` had 321.

**How.** Start from the PY-021 baseline, measure candidate families with
`--statistics`, then append only what fits:

```bash
ruff check --isolated --select FURB,PERF,PIE,N,DTZ,ERA,LOG,G,BLE,ISC,ICN,ASYNC,TID,SLF,FLY,TRY,C90,PLE,PLW --statistics .
```

```toml
[tool.ruff.lint]
# PY-021 baseline + measured additions (prefer explicit `select` over `extend-select`)
select = [
    "E", "W", "F", "B", "I", "UP", "S", "SIM", "RUF",
    "FURB", "PERF", "PIE", "N", "DTZ", "ERA", "LOG", "G", "BLE", "ISC", "ICN",
    "ASYNC", "TID", "SLF", "FLY", "TRY", "C90", "PLE", "PLW",
]
ignore = ["E501", "TRY003"]   # TRY003 forbids messages at the raise site; usually noise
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
