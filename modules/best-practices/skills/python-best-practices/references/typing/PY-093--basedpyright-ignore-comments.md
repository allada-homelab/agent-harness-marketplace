---
type: Best-Practice Rule
title: "Under basedpyright, suppress with `# pyright: ignore[rule]`, not `# type: ignore[code]`"
description: "Under basedpyright, suppress with `# pyright: ignore[rule]`; pyright ignores the code in `# type: ignore[code]`, so it silences the whole line."
tags: [typing, linting]
---

**What.** In a project type-checked by basedpyright, write
suppressions as `# pyright: ignore[reportRuleName]`. Keep
`enableTypeIgnoreComments = false` (basedpyright's default under
`"recommended"`/`"all"`) so mypy-style `# type: ignore` comments are
not honoured.

**Why.** Pyright accepts `# type: ignore[...]` but ignores whatever is
inside the brackets, so `# type: ignore[arg-type]` silences *every*
diagnostic on the line. It is a bare ignore wearing a rule code
(PY-016), and `reportUnnecessaryTypeIgnoreComment` can only flag it
once the line has no errors at all. On basedpyright 1.40.2,
`x: int = "a"  # type: ignore[nonsense-code]` is silenced under
`"standard"` and `"strict"` (where `enableTypeIgnoreComments` is on), and
`# pyright: ignore[reportUnusedVariable]` on the same error lets it
through under every mode; under `"recommended"` and `"all"` it is also
flagged as an unnecessary ignore. Observed in practice: a
`cur.execute(sql, …)  # type: ignore[arg-type]` passed under
`"strict"`, then failed under `"recommended"` with "Argument of type
`str` cannot be assigned to parameter `query` of type
`QueryNoTemplate`". The comment had been hiding a real `reportArgumentType`
error that pyright's own syntax would have named.

**How.**

```python
await cur.execute(sql, (thread_id,))  # pyright: ignore[reportArgumentType]  # psycopg wants LiteralString/Composed; sql is a module constant
```

```toml
[tool.basedpyright]
enableTypeIgnoreComments = false            # default under "recommended"/"all"; explicit under "strict"
reportIgnoreCommentWithoutRule = "error"    # no bare `# pyright: ignore`
reportUnnecessaryTypeIgnoreComment = "error"
```

**When NOT to apply.** Code that is type-checked by *both* mypy and
pyright (for example, a library with a mypy CI job plus pyright
users). There, keep `# type: ignore[mypy-code]` for mypy and add the
pyright form on the same line only where pyright also reports an
error.
