---
type: Best-Practice Rule
title: "`uv run` over manual `.venv/bin/activate`"
description: Run project commands with `uv run`, not a manually activated `.venv`; `uv run` re-checks the lock and environment.
tags: [dev-environment]
---

**What.** When running project commands (in CI, scripts, Makefiles,
anywhere), prefer:

```bash
uv run pytest
uv run python -m myapp
uv run my-cli-entry-point
```

over:

```bash
source .venv/bin/activate
pytest
```

**Why.** `uv run` does three things `source activate` doesn't:

1. **Re-checks the lockfile before executing.** If `pyproject.toml` changed since the last sync, `uv run` syncs first (or errors if `--locked` is set). Activation gives you whatever environment exists, which may be stale.
2. **Doesn't pollute the shell.** Activation modifies `PATH`, `VIRTUAL_ENV`, and your prompt for the rest of the session. `uv run` is per-invocation and leaves no trace, which is critical in CI where the next step might be sensitive to env-var pollution.
3. **Works without a shell.** Scripts that need to invoke project commands from non-shell contexts (Make, Just, GitHub Actions `run:` steps that run via a fresh shell each step) can't easily `source` something. `uv run` is one command.

There's also a performance angle: `uv run --no-sync` skips the lock
check entirely for hot inner loops (e.g. inside a test that spawns
subprocesses). Use this when you've just synced and don't want to
pay the verification cost on every invocation.

**How.**

```yaml
# GitHub Actions
- name: Test
  run: uv run pytest                          # good

# vs
- name: Test
  run: |
    source .venv/bin/activate                 # bad: env-var pollution,
    pytest                                     #      and no lock check
```

```makefile
# Makefile
.PHONY: test
test:
	uv run pytest

.PHONY: lint
lint:
	uv run ruff check .
	uv run mypy src/
```

For an *interactive* shell where you genuinely want activation
(debugging, exploration), `source .venv/bin/activate` is fine — but
`uv sync` first to make sure it's current.

**When NOT to apply.** Two cases:

1. **Persistent interactive sessions** where you'd rather `python` works without prefix. Activate consciously and remember to sync first.
2. **Performance-critical hot loops** where the sync check is measurable overhead. Use `uv run --no-sync` after a known-good sync.
