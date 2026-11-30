---
type: Best-Practice Rule
title: Don't commit `requirements.txt` alongside `uv.lock`
description: Don't commit `requirements.txt` alongside `uv.lock`; generate it as a build artifact via `uv export --locked --format requirements.txt --no-dev` (`--no-emit-project` or `--no-editable`), or if forced, with the SHA-pinned `uv-export` pre-commit hook plus a CI diff check.
tags: [lockfile, dependencies]
x-bp-when: requirements-files
---

**What.** Pick one source of truth. If your toolchain is uv, the
lockfile is `uv.lock`. Don't *also* commit a `requirements.txt` that
duplicates it.

**Why.** Two sources of truth drift. Concrete failure modes:

1. **Deploy uses stale requirements.** A common pattern is "we use uv locally but our deploy pipeline reads requirements.txt." When someone updates `pyproject.toml` and `uv.lock` but forgets to regenerate `requirements.txt`, deploys silently install old versions.
2. **The two files disagree about extras / dev deps.** The published requirements often doesn't include dev groups; over time it drifts further from what the lockfile actually represents.

uv's own docs say: "In general, we recommend against using both a
`uv.lock` and a `requirements.txt` file."
([uv export docs](https://docs.astral.sh/uv/concepts/projects/export/))

**How.** If a downstream tool genuinely requires `requirements.txt`
(AWS Lambda layers, older PaaS deploys, certain Terraform providers),
generate it in CI as a build artifact using `--locked` so a stale lock
fails the build:

```bash
# Dependency-only artifact (e.g. a Lambda layer installed separately from the app)
uv export --locked --format requirements.txt \
  --no-hashes --no-dev --no-emit-project \
  -o requirements.txt

# Bundle that includes the project itself (e.g. a Lambda zip — --no-editable avoids `-e .`)
uv export --locked --format requirements.txt \
  --no-hashes --no-dev --no-editable \
  -o requirements.txt
```

```yaml
# .github/workflows/deploy.yml
jobs:
  deploy:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@<40-char-commit-sha> # v5.0.0
      - uses: astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0
        with:
          version: "0.13.7"
      - name: Export requirements.txt for deploy
        run: |
          uv export --locked --format requirements.txt \
            --no-hashes --no-dev --no-emit-project \
            -o requirements.txt
          # use requirements.txt for the deploy step — don't commit it
      - name: Build & deploy artifact
        run: |
          pip install -r requirements.txt --target ./package
          cd package && zip -r ../layer.zip .
```

Flag rationale:

- `--locked` — fails loudly if `uv.lock` is out of date with `pyproject.toml`. Use `--frozen` only after a separate `uv lock --check` gate.
- `--no-dev` — strips dev-group deps (`pytest`, linters) from the production export.
- `--no-emit-project` — omits the project itself when the layer holds dependencies only.
- `--no-editable` — emits `.` instead of `-e .` when the export bundles the project itself (editable installs break inside zips/layers).
- `--no-hashes` — optional when downstream `pip install -r` doesn't need hash lines (keep hashes if your deploy enforces `--require-hashes`).

If a CI gate or organization *insists* on a committed `requirements.txt`,
generate it with the `uv-export` hook from
[astral-sh/uv-pre-commit](https://docs.astral.sh/uv/guides/integration/pre-commit/)
(pinned by full commit SHA per
[PY-024](../../../python-best-practices/references/linting/PY-024--pre-commit-ruff-order.md))
and verify in CI that the committed copy matches a fresh export. The
hook's defaults are `--frozen --output-file=requirements.txt --quiet`
([.pre-commit-hooks.yaml](https://github.com/astral-sh/uv-pre-commit/blob/0.13.7/.pre-commit-hooks.yaml));
setting `args` replaces them, so pass `--locked` (plus `--no-header` if
you diff via stdout, since the default header embeds the `-o` path):

```yaml
# .pre-commit-config.yaml
repos:
  - repo: https://github.com/astral-sh/uv-pre-commit
    rev: <40-char-commit-sha>  # frozen: 0.13.7
    hooks:
      - id: uv-export
        args: [--locked, --no-hashes, --no-dev, --no-header, --output-file=requirements.txt, --quiet]
```

```bash
# CI check — matches the committed file generated with --no-header
uv export --locked --format requirements.txt --no-hashes --no-dev --no-header \
  | diff -u requirements.txt - || \
  { echo "requirements.txt is stale; regenerate with 'uv export'"; exit 1; }
```

When downstream tools support PEP 751 (`pip>=26.1`), prefer
`uv export --locked --format pylock.toml` (UVP-062) over
`requirements.txt` — the same "generate, don't commit" rule applies.

**When NOT to apply.** Pure interop scripts that need a one-shot
requirements.txt — generate, use, throw away. The rule is about
*committed* requirements.txt alongside the lockfile.
