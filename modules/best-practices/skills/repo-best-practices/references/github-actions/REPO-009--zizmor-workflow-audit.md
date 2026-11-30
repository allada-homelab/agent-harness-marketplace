---
type: Best-Practice Rule
title: Statically audit GitHub Actions workflows (zizmor) for injection, over-broad permissions, persisted credentials and unpinned actions
description: Statically audit workflows with `zizmor` (pre-commit + SARIF in CI) for injection, over-broad permissions, persisted credentials, and unpinned actions.
tags: [ci, supply-chain, linting]
x-bp-when: github-actions
---

**What.** Run `zizmor` as a pre-commit hook (and in CI, optionally
uploading SARIF to GitHub Code Scanning) against every workflow file,
`.github/dependabot.yml`, `action.yml`, and `.pre-commit-{config,hooks}.yaml`
to catch template injection ([REPO-020](REPO-020--untrusted-expressions-env.md)), over-broad
`permissions:` ([REPO-010](REPO-010--empty-default-permissions.md)), persisted credentials
([REPO-026](REPO-026--checkout-persist-credentials.md)), and unpinned actions ([REPO-019](REPO-019--action-commit-sha-pinning.md)).

**Why.** These are the exact vulnerability classes exploited in GitHub
Actions supply-chain incidents: untrusted `${{ }}` values interpolated into
shell commands, over-privileged tokens, and mutable action tags. Catching
them statically before merge is far cheaper than incident response.
Source: https://docs.zizmor.sh/

> `zizmor` is a static analysis tool for your CI/CD.
> It can find and fix security issues in common CI/CD setups,
> including GitHub Actions, Dependabot, and pre-commit.

**How.** In `.pre-commit-config.yaml` ([REPO-001](../hooks-and-bots/REPO-001--pre-commit-config-artifact.md)):

```yaml
  # Static analysis of workflows, dependabot.yml, and pre-commit config.
  - repo: https://github.com/zizmorcore/zizmor-pre-commit
    rev: c92afdf2c6ca336aaa8f39e2bd8d48f62dbd8e1f  # frozen: v1.31.1
    hooks:
      - id: zizmor
```

To also publish findings to GitHub's Security tab in CI, emit SARIF:

```bash
zizmor --format=sarif .github/workflows > zizmor.sarif
```

Pair with `github/codeql-action/upload-sarif@<40-char-sha>` under a job
granted `security-events: write`. See [REPO-019](REPO-019--action-commit-sha-pinning.md),
[REPO-020](REPO-020--untrusted-expressions-env.md), and [REPO-026](REPO-026--checkout-persist-credentials.md) for the canonical fixes
for the findings `zizmor` raises.

**When NOT to apply.** A repo with no `.github/workflows/` (no GitHub
Actions CI) has nothing for `zizmor` to audit; a repo whose workflows are
all centrally generated and audited by a platform team upstream may run
`zizmor` in the generator repo instead.
