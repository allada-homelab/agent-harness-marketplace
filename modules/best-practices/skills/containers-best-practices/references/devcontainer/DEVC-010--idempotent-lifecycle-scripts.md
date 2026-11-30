---
type: Best-Practice Rule
title: Lifecycle scripts must be idempotent
description: Lifecycle scripts must be idempotent (they re-run on rebuild).
tags: [hooks, reproducibility]
x-bp-when: devcontainer
---

**What.** Every `*Command` hook may run more than once (especially
`postStartCommand`). Scripts must produce the same result whether run once
or fifty times.

**Why.** A `postCreateCommand` of `cp .env.template .env` overwrites edits
on every rebuild. A `postStartCommand` of `pre-commit install` is fine
(idempotent). A `postCreateCommand` that appends to `~/.bashrc` will
accumulate duplicates.

**How.**

```bash
# good — idempotent
cp -n .env.example .env || true          # -n: don't overwrite existing
git config --global init.defaultBranch main
pre-commit install --install-hooks

# bad — destroys user edits
cp .env.example .env
```

Test by running the lifecycle command twice in a row — output should
converge to a stable state.

**When NOT to apply.** Genuinely first-time-only operations belong in
`onCreateCommand`, which runs once. But idempotency is still a good
defensive habit.
