---
type: Best-Practice Rule
title: Use ruff range suppression for multi-line blocks
description: "Use ruff range suppression (`# ruff: disable[CODE]` / `# ruff: enable[CODE]`, ≥0.15) for multi-line blocks; always name the code and close every disable with a matching enable (`RUF104`)."
tags: [linting]
x-bp-when: ruff
x-bp-requires: ruff>=0.15
generated: {by: "process:rules-sweep", at: "2026-12-21T11:32:10.347045Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:32:10.347045Z", x-bp-against: "ruff 0.17.8 (9c57bfb5156c)"}
---

**What.** Ruff 0.15+ supports block-level suppression:
`# ruff: disable[CODE]` opens a suppressed range and `# ruff: enable[CODE]`
closes it; `# ruff: file-ignore[CODE]` suppresses for a whole file. Use
it for generated-code sections, migration chunks, or embedded
third-party code where per-line `# noqa` would be noise.

**Why.** Scattering `# noqa: CODE` across 10+ consecutive lines is
visual clutter and easy to get inconsistent. A single
disable/enable pair brackets the block cleanly.

**How.**

```python
# ruff: disable[E501]
LONG_GENERATED_TABLE = [
    "................................................................ very long",
    "................................................................ very long",
]
# ruff: enable[E501]
```

Close every `# ruff: disable[CODE]` with a `# ruff: enable[CODE]` that
lists the identical codes. An unmatched disable becomes an implicit
range that runs to the end of the enclosing scope — at module scope,
the rest of the file
([Block-level suppression](https://docs.astral.sh/ruff/linter/#block-level)).
Ruff reports each implicit range as `RUF104`. On ruff 0.17.3 an
unmatched `# ruff: disable[F401]` at the top of a module suppressed
`F401` for every import below it and reported
`RUF104 Suppression comment without matching #ruff:enable comment`.
Keep `RUF104` enabled; it is part of the `RUF` family PY-021 selects.

Always name the rule code; never a bare `# ruff: disable`. Keep per-line
`# noqa: CODE` (PY-016) for targeted single-line suppressions — range
suppression is for blocks.

**When NOT to apply.** Single-line or single-statement suppressions —
those stay as `# noqa: CODE` (PY-016), which is more local. `RUF100` flags
an unused suppression in either form, `noqa` or a `ruff: disable` range
(observed on ruff 0.17.8; PY-025).
