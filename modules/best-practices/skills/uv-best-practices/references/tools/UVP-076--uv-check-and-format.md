---
type: Best-Practice Rule
title: "`uv check` runs the locked ty; `uv format` ignores the locked ruff"
description: "`uv check` runs the locked ty; `uv format` ignores the locked ruff."
tags: [linting, formatting, versioning]
x-bp-requires: "uv>=0.11.25 (preview: check-command), uv>=0.8.13 (preview: format-command)"
---

**What.** `uv check` (type-check with ty) and `uv format` (format with
Ruff) are experimental in uv 0.13.5; each prints a warning naming its
preview feature. If you adopt them, know they pick tool versions
differently. `uv check` syncs the project and uses the `ty` from the
locked dev group (UVP-040). `uv format` picks its own Ruff from a
built-in version range and ignores the `ruff` pin in `uv.lock`, so pass
`--version` to match the lock.

**Why.** With `ruff==0.14.14` locked, `uv format` in uv 0.13.5 resolved
and ran Ruff 0.15.22 (`` DEBUG Resolved `ruff@>=0.15, <0.16` to `ruff==0.15.22` ``),
while `uv run ruff format` and pre-commit (REPO-001) run 0.14.14. A Ruff
minor release can change formatting, so the two commands fight over the
same files. Both commands are preview and can change in any release.

**How.**

```bash
uv --preview-features check-command check            # uses the locked ty
uv --preview-features format-command format --check --version 0.14.14   # match ruff in uv.lock
```

A live run without the flag prints, for example:
`` warning: `uv format` is experimental and may change without warning. Pass `--preview-features format-command` to disable this warning. ``

**When NOT to apply.** Projects whose hooks and CI already call
`uv run ruff format` and `uv run ty check` from the locked dev group gain
nothing from switching; keep one way of running each tool.
