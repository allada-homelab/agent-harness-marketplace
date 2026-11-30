---
name: repo-best-practices
description: Use when editing repository hygiene, Git config, and CI plumbing — .pre-commit-config.yaml hooks, .github/dependabot.yml or Renovate config, GitHub Actions workflows (.github/workflows/*.yml, SHA pinning, OIDC, permissions, concurrency, timeout-minutes, runs-on, zizmor, actions.lock / gh-actions-lock), CodeQL, secret scanning push protection (gitleaks), Repository Rulesets, CODEOWNERS, .gitignore/.env hygiene, .gitattributes/.editorconfig, or justfile task-runner recipes. Covers the REPO- rule family. Language-agnostic repo plumbing; language rules live in the language skills.
user-invocable: false
---

# Repository best practices

A curated rule set for language-agnostic repository plumbing: commit hooks,
dependency-update bots, `.gitignore`/`.gitattributes` hygiene, task runners,
review routing, branch rulesets, and GitHub Actions workflow security.

## Start here — read `./references/`, not just the rule index

The rule index below is a **map, not the full guidance** — one-line summaries
omit exact workflow YAML, pin formats, security caveats, and exceptions.

1. **Applying or auditing any rule:** Open the corresponding `./references/` file
   ([`hooks-and-bots.md`](./references/hooks-and-bots.md) or
   [`github-actions.md`](./references/github-actions.md)) and read the full
   **What / Why / How / When NOT to apply** entry before editing or flagging code.
2. **Explaining changes:** Cite the stable rule ID (e.g., `REPO-019`, `REPO-024`).
3. **Language-specific rules:** Delegate Python/uv/container specifics to
   [`python-best-practices`](../python-best-practices/SKILL.md),
   [`uv-best-practices`](../uv-best-practices/SKILL.md), and
   [`containers-best-practices`](../containers-best-practices/SKILL.md).

## When to apply this skill

Activate when any of these are true:

- Editing or reviewing `.pre-commit-config.yaml`, `.github/dependabot.yml`, Renovate config, `.github/CODEOWNERS`, `.gitignore`, `.gitattributes`, `.editorconfig`, a `justfile`, or any `.github/workflows/*.yml`.
- Asking about pre-commit hooks, Dependabot or Renovate (cooldowns, ecosystems, no auto-merge), secret scanning (gitleaks, push protection), CodeQL, workflow dependency lockfiles (`actions.lock` / `gh-actions-lock`), keeping local checks and CI in sync, code-owner review, Repository Rulesets, zizmor, SHA pinning, expression injection, `pull_request_target`, OIDC publishing, build provenance attestations, `runs-on`, `concurrency`, `timeout-minutes`, or `permissions:` / `GITHUB_TOKEN` scopes.
- Referencing a `REPO-` rule ID.

## Coverage

Topics the rule index covers:

- **Hooks, bots & repo hygiene** — first-class `.pre-commit-config.yaml` and `repo: meta` drift checks, single dependency bot (Dependabot or Renovate) with cooldown, local + CI secret scanning (gitleaks) and GitHub push protection, `justfile`/CI parity tests, `CODEOWNERS` with `.github/` ownership, `.env*` `.gitignore` discipline, `.gitattributes` and `.editorconfig`.
- **GitHub Actions & repository security** — full 40-char SHA pinning for third-party actions and reusable workflows, `zizmor` static analysis + SARIF, least-privilege `permissions: {}`, `persist-credentials: false`, safe `env:` passing against expression injection, `pull_request_target`/`workflow_run` checkout hygiene, OIDC federation + protected Environments, `actions.lock` workflow lockfiles, CodeQL default setup, Repository Rulesets, versioned `runs-on` images, `concurrency` cancellation, `timeout-minutes`, and SLSA build provenance attestations.

## Applicability

Rules with no `when:` tag apply to every repository. A tagged rule applies only
when its tag's check matches.

| Tag | Applies when | Detect |
|---|---|---|
| `pre-commit` | Repo uses pre-commit hooks | `git ls-files \| grep -qE '(^\|/)\.pre-commit-config\.ya?ml$'` |
| `dependabot` | Repo configures Dependabot or Renovate | `git ls-files \| grep -qE '(^\|/)\.github/dependabot\.ya?ml$\|(^\|/)\.?renovate(rc)?\.json5?$\|(^\|/)\.github/renovate\.json5?$'` |
| `just` | Repo uses a `justfile` task runner | `git ls-files \| grep -qiE '(^\|/)\.?justfile$'` |
| `github-hosted` | Repo is hosted on GitHub | `git remote -v 2>/dev/null \| grep -qi 'github\.com'` |
| `github-actions` | Repo defines GitHub Actions workflows | `git ls-files .github/workflows \| grep -qE '\.ya?ml$'` |

Last checked on 2026-11-30 against GitHub Actions secure-use docs, Dependabot
options reference, `zizmor`, `gitleaks`, `just`, and `ruff 0.17.3`.

## Rules — Hooks, bots and review routing

See [`references/hooks-and-bots.md`](./references/hooks-and-bots.md).

- **REPO-001** — Treat `.pre-commit-config.yaml` as a first-class artifact: SHA-pinned remote hooks, local hooks running the project's own lockfile-pinned tools, and a why-comment on every hook. _(when: pre-commit)_
- **REPO-002** — Use one dependency bot (Dependabot or Renovate) across every ecosystem in the repo with a cooldown and no auto-merge. _(when: dependabot)_
- **REPO-004** — Secret-scan the repo itself (gitleaks, detect-secrets, or trufflehog) on staged commits locally and on PR ranges + scheduled full history in CI.
- **REPO-007** — Make every CI step call a `just` recipe, have `just check` run them all, and enforce parity plus `just --list` help text with a test. _(when: just)_
- **REPO-008** — Keep a `CODEOWNERS` file for review routing, with an explicit owner for `.github/` and the file itself.
- **REPO-012** — Turn on GitHub secret scanning push protection for server-side blocking of commits containing secrets. _(when: github-hosted)_
- **REPO-015** — Add pre-commit's built-in `repo: meta` hooks (`check-hooks-apply`, `check-useless-excludes`) so dead hooks and excludes fail. _(when: pre-commit)_
- **REPO-024** — Keep `.env*` and local secret files in `.gitignore`, verify none are tracked via `git ls-files`, and commit `!.env.example` with placeholders only.
- **REPO-025** — Commit `.gitattributes` (`* text=auto eol=lf` and `linguist-generated=true` for lockfiles) and `.editorconfig` for cross-platform line endings and readable diffs.

## Rules — GitHub Actions

See [`references/github-actions.md`](./references/github-actions.md).

- **REPO-009** — Statically audit workflows with `zizmor` (pre-commit + SARIF in CI) for injection, over-broad permissions, persisted credentials, and unpinned actions. _(when: github-actions)_
- **REPO-010** — Start workflows from `permissions: {}` and grant each job only the `GITHUB_TOKEN` scopes it needs. _(when: github-actions)_
- **REPO-011** — Commit a workflow dependency lockfile (`gh actions-lock`) and run `gh actions-lock --verify` in CI. _(when: github-actions)_ _(requires gh-actions-lock>=0.2 (preview))_
- **REPO-013** — Turn on CodeQL code scanning with default setup. _(when: github-hosted)_
- **REPO-016** — Pin `runs-on` to a versioned runner image (`ubuntu-24.04`), not `ubuntu-latest`; `-latest` migrates over 1–2 months and changes your toolchain without a commit. _(when: github-actions)_
- **REPO-017** — Add `concurrency` keyed on workflow + ref with `cancel-in-progress: true` to PR/CI workflows; never cancel runs on the default branch, releases, or deploys. _(when: github-actions)_
- **REPO-018** — Set `timeout-minutes` on every job (2–3× normal runtime); the default is 360, so a hung step holds the runner for 6 hours. _(when: github-actions)_
- **REPO-019** — Pin every third-party GitHub Action and reusable workflow to a full 40-char commit SHA with a `# vX.Y.Z` version comment. _(when: github-actions)_
- **REPO-020** — Never interpolate untrusted `${{ github.event.* }}`, `${{ inputs.* }}`, or `${{ matrix.* }}` directly into `run:` scripts; pass via `env:` and quote `"$VAR"`. _(when: github-actions)_
- **REPO-021** — Never check out untrusted PR head code inside `pull_request_target` or `workflow_run` workflows. _(when: github-actions)_
- **REPO-022** — Use OIDC short-lived federation (`id-token: write`) and protected GitHub Environments instead of long-lived secrets, isolating build/test from publish/deploy jobs. _(when: github-actions)_
- **REPO-023** — Protect the default branch with Repository Rulesets requiring pull requests, status checks, code-owner approval, and blocking force-pushes and deletions. _(when: github-hosted)_
- **REPO-026** — Set `persist-credentials: false` on `actions/checkout` unless a later step explicitly pushes to the repository. _(when: github-actions)_
- **REPO-027** — Attach immutable SLSA build provenance attestations (`actions/attest-build-provenance`) to released artifacts. _(when: github-actions)_
