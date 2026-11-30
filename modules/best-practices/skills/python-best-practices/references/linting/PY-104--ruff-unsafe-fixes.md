---
type: Best-Practice Rule
title: Never apply ruff's unsafe fixes unattended
description: "Never apply ruff's unsafe fixes unattended: no `unsafe-fixes = true`, no `--unsafe-fixes` in hooks or CI; review with `--unsafe-fixes --diff` by hand."
tags: [linting, code-review]
x-bp-when: ruff
---

**What.** Never set `unsafe-fixes = true` in ruff's config, and never
pass `--unsafe-fixes` in a pre-commit hook or a CI fix step. Plain
`--fix` applies only safe fixes. Apply unsafe fixes by hand: preview
them with `--unsafe-fixes --diff`, review, then apply.

**Why.** The ruff docs say safe fixes keep the meaning of the code,
but "the meaning could change when applying unsafe fixes"
([Fix safety](https://docs.astral.sh/ruff/linter/#fix-safety)). An
unsafe fix can change runtime behavior, remove comments, or both. On
ruff 0.17.3, `RUF015`'s unsafe fix rewrote `list(xs)[0]` to
`next(iter(xs))`, which raises `StopIteration` instead of `IndexError`
on an empty input. A plain `--fix` run left the line alone and
reported `No errors would be fixed (1 fix available with
--unsafe-fixes)`. With `unsafe-fixes = true` in `pyproject.toml`, a
plain `--fix` applied the rewrite, so the config setting turns every
hook and CI fix step unsafe.

**How.**

```bash
ruff check --fix .                         # hooks and CI: safe fixes only
ruff check --unsafe-fixes --diff .         # by hand: preview unsafe fixes
ruff check --unsafe-fixes --fix path/to/reviewed.py
```

To make a rule's fix safe project-wide after you have reviewed its
behavior, use `lint.extend-safe-fixes = ["RUF015"]` rather than
enabling every unsafe fix.

**When NOT to apply.** A one-off, reviewed migration on a branch,
where every resulting change goes through code review before merge.
