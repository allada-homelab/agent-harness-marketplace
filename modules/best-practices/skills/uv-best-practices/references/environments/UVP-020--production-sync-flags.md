---
type: Best-Practice Rule
title: "Production sync incantation: `uv sync --locked --no-dev --no-editable`"
description: "Production sync: `uv sync --locked --no-dev --no-editable`; a partial `--no-install-project` layer is always followed by a full sync."
tags: [reproducibility, image-size, lockfile]
---

**What.** The canonical production install command is:

```bash
uv sync --locked --no-dev --no-editable
```

Each flag closes a specific failure mode. They're not optional
together.

**Why.** Three separate failures, one per flag:

1. **Without `--locked`** — bare `uv sync` happily updates the lockfile if `pyproject.toml` has drifted. In production, that means the install can pick up versions different from what was reviewed in the PR / tested in CI. `--locked` enforces "use the committed lockfile, fail loudly if it's stale."
2. **Without `--no-dev`** — pytest, ruff, mypy, and any other dev-group deps ship into the production image. Bloat at best; an attack surface at worst (dev tools often have privileged paths and broad permissions).
3. **Without `--no-editable`** — the project itself is installed as an editable link pointing into the build context. In a Docker build, this works during the build (source is present), but in the final image when source is `COPY`'d via a different path or stripped, `import myapp` either fails or picks up a stale copy. `--no-editable` installs a real wheel that doesn't depend on the source tree's location.

**How.**

```bash
# Generic production deploy: fail loudly if lockfile is stale;
# install only prod deps; install project as a non-editable wheel
uv sync --locked --no-dev --no-editable
```

For multi-stage Dockerfile builds (two-pass `--no-install-project` layer
caching, copying `/app/.venv` into the final image, and `--locked` vs
`--frozen` in containers), see
[UV-002](../../../containers-best-practices/references/uv-python/UV-002--uv-two-pass-sync.md),
[UV-005](../../../containers-best-practices/references/uv-python/UV-005--locked-vs-frozen.md),
and [UV-006](../../../containers-best-practices/references/uv-python/UV-006--no-editable-venv-copy.md)
in `containers-best-practices`.

If you have additional groups beyond `dev` that shouldn't ship in
production (test, docs), exclude them too. `--no-default-groups` is
the broad hammer; per-group with `--no-group <name>` is surgical:

```bash
uv sync --locked --no-default-groups --no-editable
# or
uv sync --locked --no-group dev --no-group test --no-group docs --no-editable
```

**When NOT to apply.** Dev images that *want* the editable install
(so source changes show up without re-syncing) — omit `--no-editable`.
Dev images that need pytest available — omit `--no-dev`. The full
incantation is for *production*; pick the subset that matches your
stage.
