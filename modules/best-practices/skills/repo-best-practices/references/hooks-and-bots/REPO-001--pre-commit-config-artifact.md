---
type: Best-Practice Rule
title: pre-commit as a first-class, incident-commented config artifact
description: "Treat `.pre-commit-config.yaml` as a first-class artifact: SHA-pinned remote hooks, local hooks running the project's own lockfile-pinned tools, and a why-comment on every hook."
tags: [linting, dev-environment, documentation]
x-bp-when: pre-commit
---

**What.** Maintain `.pre-commit-config.yaml` as a first-class repository
artifact: pin every remote hook repository to a full 40-char commit SHA,
run language linters/formatters as `repo: local` hooks backed by the
project's own lockfile-pinned toolchain (`uv`, `pnpm`, `go tool`, `cargo`),
and comment every hook with the failure mode it prevents.

**Why.** A hook config copied piecemeal from docs drifts silently: tags get
moved upstream, hook versions diverge from what CI and editors run, and
nobody knows why an exclude or hook order exists. Running project-owned
tools via `repo: local` guarantees commit hooks, local dev, and CI execute
the exact same tool version and config; commenting each hook keeps the
reasoning intact after the original author moves on.
Source: https://github.com/astral-sh/ruff/blob/0.17.3/docs/integrations.md

> Ruff can be used as a [pre-commit](https://pre-commit.com) hook via [`ruff-pre-commit`](https://github.com/astral-sh/ruff-pre-commit):

**How.** Illustrative config (using Python/`uv` + `ruff` as the local
toolchain example; substitute `go tool`, `pnpm exec`, or `cargo` in other
ecosystems):

```yaml
# One hook config runs everywhere: on commit (`pre-commit install`), locally, and in CI.
# Remote hooks are pinned to full commit SHAs (`pre-commit autoupdate --freeze` writes this form;
# the `# frozen:` comment records the tag). Tags can be moved; SHAs cannot.
repos:
  - repo: https://github.com/pre-commit/pre-commit-hooks
    rev: 3e8a8703264a2f4a69428a0aa4dcb512790b2c8c  # frozen: v6.0.0
    hooks:
      - id: check-merge-conflict
      - id: end-of-file-fixer
      - id: trailing-whitespace

  # Secret scanning (REPO-004): catch a leaked token before it enters a commit.
  - repo: https://github.com/gitleaks/gitleaks
    rev: 83d9cd684c87d95d656c1458ef04895a7f1cbd8e  # frozen: v8.30.1
    hooks:
      - id: gitleaks

  # Local hooks run the project's own lockfile-pinned tools so hooks, CI, and editors agree.
  # Example for a Python/uv repo (--frozen forbids mutating uv.lock during a hook):
  - repo: local
    hooks:
      # Lint (with fixes) before format: a lint fix can emit code the formatter must rewrite.
      - id: ruff-check
        name: ruff check
        entry: uv run --frozen ruff check --force-exclude --fix --exit-non-zero-on-fix
        language: system
        types_or: [python, pyi]
        require_serial: true
      - id: ruff-format
        name: ruff format
        entry: uv run --frozen ruff format --force-exclude
        language: system
        types_or: [python, pyi]
        require_serial: true
```

For Python-specific ruff hook ordering and `--force-exclude` details, see
[PY-024](../../../python-best-practices/references/linting/PY-024--pre-commit-ruff-order.md) in
`python-best-practices`.

**When NOT to apply.** A single-purpose throwaway script or a repository
with no CI to mirror doesn't need the full remote/local split; a couple of
basic hooks are enough until the config grows past what is self-evident
from hook IDs alone.
