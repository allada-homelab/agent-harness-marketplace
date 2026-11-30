---
type: Best-Practice Rule
title: Use targeted `uv lock --upgrade-package <name>` over blanket `uv lock --upgrade`
description: Use targeted `uv lock --upgrade-package <name>` over blanket `uv lock --upgrade`; a constraint edit or a branch Git dep does not move the lock without `--upgrade-package`.
tags: [lockfile, dependencies]
---

**What.** When updating dependencies, prefer:

```bash
uv lock --upgrade-package requests          # only requests + its transitives
uv lock --upgrade-package "requests<3"      # upgrade within a bound; pyproject.toml unchanged
```

over:

```bash
uv lock --upgrade                            # everything
```

The blanket form is correct for scheduled refreshes (e.g. weekly
Dependabot-equivalent). The targeted form is correct for everyday
"I need to update X" workflows.

**Why.** Blanket `--upgrade` re-resolves every dependency, including
transitives, against latest constraints. Three failure modes:

1. **Surprise breaking changes.** An unrelated dep silently jumps a major version because nothing was holding it back. The PR diff is enormous; reviewers can't tell what's intentional vs incidental.
2. **Hard-to-bisect production regressions.** When a regression ships, "which dep change caused it?" is unanswerable when 47 packages changed in one PR. Targeted upgrades produce small auditable diffs.
3. **Defeats Renovate / Dependabot intent.** Those tools open one PR per dep update for exactly this reason — to keep the review surface small. Running `uv lock --upgrade` by hand on every refresh undoes that property.

**How.**

```bash
# Day-to-day: update one thing
uv lock --upgrade-package fastapi
git add uv.lock
git commit -m "Bump fastapi to latest"

# Raise the floor in pyproject.toml and move the lock to the latest match
uv add 'fastapi>=0.110' --upgrade-package fastapi

# Scheduled refresh — accept all updates that pass tests
uv lock --upgrade
# review the diff in PR; reviewers should be the deps team, not feature reviewers
```

A constraint edit alone (`uv add 'fastapi>=0.110'` without
`--upgrade-package`) moves the locked version only if the old version
no longer satisfies the new constraint
([managing dependencies](https://docs.astral.sh/uv/concepts/projects/dependencies/#changing-dependencies)).

Important: the lockfile is **not** invalidated by upstream releases.
Running `uv sync --locked` doesn't auto-discover newer versions. You
explicitly choose when to refresh. The same holds for a Git dependency
on a branch: uv keeps the commit SHA in `uv.lock` until `--upgrade` or
`--upgrade-package <name>` is passed
([upgrading locked package versions](https://docs.astral.sh/uv/concepts/projects/sync/#upgrading-locked-package-versions)).

**When NOT to apply.** Initial scaffolding of a project, where the
lockfile is empty and the first `uv lock` legitimately resolves
everything. After that, targeted is the default.
