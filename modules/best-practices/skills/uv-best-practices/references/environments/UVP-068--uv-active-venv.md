---
type: Best-Practice Rule
title: Use `--active` to make uv respect an activated venv
description: uv ignores `VIRTUAL_ENV` in projects; pass `--active` to use the activated venv, since there is no env-var form.
tags: [dev-environment]
---

**What.** By default uv ignores `VIRTUAL_ENV` and manages its own `.venv`
at the project root. The `--active` flag tells uv to use the
currently-activated environment instead. There is no environment-variable
form: `UV_ACTIVE=1` is not a documented uv variable and has no effect.

**Why.** This is the most common "uv is ignoring my venv" confusion:
`source custom-venv/bin/activate && uv sync` creates a *second* `.venv`
at the project root rather than syncing into the activated one, with only
a warning that `VIRTUAL_ENV` "will be ignored".
The right tool depends on intent — a fixed path wants
`UV_PROJECT_ENVIRONMENT` (UVP-022); deferring to whatever's active wants
`--active`.

**How.**

```bash
source /path/to/custom-venv/bin/activate
uv sync --active        # sync into the activated venv, not ./.venv
```

**When NOT to apply.** Projects with a fixed environment path — set
`UV_PROJECT_ENVIRONMENT` (UVP-022) instead. Don't bake `--active` into
CI scripts, where the "active" venv may be an unrelated leftover from
a previous step; pin the path explicitly there.
