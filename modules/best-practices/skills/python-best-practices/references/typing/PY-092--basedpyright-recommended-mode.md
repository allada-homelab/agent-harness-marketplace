---
type: Best-Practice Rule
title: On basedpyright, start from `typeCheckingMode = "recommended"` (or `"all"`), not `"strict"`
description: On basedpyright, start from `typeCheckingMode = "recommended"` (or `"all"`), not `"strict"` — strict leaves every basedpyright-only rule off; downgrade per rule for untyped deps.
tags: [typing, configuration]
---

**What.** Configure basedpyright in `[tool.basedpyright]` with
`typeCheckingMode = "recommended"` (basedpyright's own default) or
`"all"`. Then switch off, rule by rule, only the diagnostics a
dependency you don't control makes unfixable. Don't set `"strict"`:
it is pyright's strict preset and leaves every basedpyright-only rule
off.

**Why.** On basedpyright, `"strict"` is a *downgrade*. `"recommended"`
and `"all"` turn on every rule, including the basedpyright-only ones
`"strict"` never enables: `reportAny`, `reportExplicitAny`,
`reportUnusedCallResult`, `reportImplicitOverride`,
`reportUnannotatedClassAttribute`, `reportIgnoreCommentWithoutRule` and
`reportUnnecessaryTypeIgnoreComment`. They also default
`strictGenericNarrowing` and `deprecateTypingAliases` on. The two
presets differ only in severity. `"recommended"` keeps the newer rules
at warning but sets `failOnWarnings = true`, so CI still fails;
`"all"` makes them errors. Measured on a LangGraph example project
(basedpyright 1.40.1, 11 files): `"strict"` reported 0 diagnostics,
while `"recommended"` reported 1 error and 227 warnings. Of those,
`reportAny` (103), `reportExplicitAny` (89) and
`reportUnusedCallResult` (24) were noise from untyped dependencies.
The rest were real: two stale `# pyright: ignore` comments, nine
unannotated class attributes, and a suppression `"strict"` had been
honouring with the wrong syntax (PY-093).

**How.**

```toml
[tool.basedpyright]
typeCheckingMode = "recommended"
pythonVersion = "3.14"
# Per-rule downgrades, each justified by a dependency gap, not by this code:
reportMissingTypeStubs = "none"      # library ships no stubs
reportUnknownMemberType = "none"     # library's overloads leak Unknown
reportAny = "none"                   # library returns Any; noise is not this code's fault
reportExplicitAny = "none"           # deliberate dict[str, Any] at a JSON boundary
reportUnusedCallResult = "none"      # `_ = ...` on every fire-and-forget call hurts readability
# Already reported by ruff (F401, F841, ARG) — don't report twice:
reportUnusedImport = "none"
reportUnusedVariable = "none"
reportUnusedParameter = "none"
```

To adopt this on an existing codebase without fixing everything first,
run `basedpyright --writebaseline`. It records current diagnostics in
`.basedpyright/baseline.json`, so only new ones fail; commit that file
and let it shrink. basedpyright prints GitHub Actions annotations
(`::error file=…`) on its own when `GITHUB_ACTIONS=true`, and
`--gitlabcodequality <file>` writes a GitLab Code Quality report.

**When NOT to apply.** Projects on plain `pyright` or Pylance:
`"recommended"` and `"all"` don't exist there, so `"strict"` (PY-012)
is the strongest preset. Also hold off where a codebase leans so
heavily on `Any`-returning libraries that only `reportAny` and
`reportExplicitAny` would remain switched off. `"recommended"` still
adds `reportUnnecessaryTypeIgnoreComment` and
`reportIgnoreCommentWithoutRule`, so turn those two on individually
under `"strict"` instead.
