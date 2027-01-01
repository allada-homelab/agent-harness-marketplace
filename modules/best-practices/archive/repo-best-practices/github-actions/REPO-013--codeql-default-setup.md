---
type: Best-Practice Rule
title: Turn on CodeQL code scanning with default setup
description: Turn on CodeQL code scanning with default setup.
tags: [supply-chain, ci, input-validation]
x-bp-when: github-hosted
---

**What.** Enable CodeQL **default setup** (Settings → Advanced Security →
CodeQL analysis → Set up → Default). With no workflow file to maintain,
it scans the default branch and protected branches on push, pull requests
against them, and on a weekly schedule, automatically picking up new
CodeQL languages including GitHub Actions workflows.

**Why.** Secret scanning ([REPO-004](../hooks-and-bots/REPO-004--repo-secret-scanning.md),
[REPO-012](../hooks-and-bots/REPO-012--push-protection-secret-scanning.md)) catches credentials, not
vulnerable code; `zizmor` ([REPO-009](REPO-009--zizmor-workflow-audit.md)) audits only CI/CD config.
Without code scanning, injection or path-traversal flaws in application
code have no automated security gate before merge. Default setup is free
for public repositories; private and internal ones need GitHub Code
Security.
Source: https://docs.github.com/en/code-security/how-tos/find-and-fix-code-vulnerabilities/configure-code-scanning/configure-code-scanning.md

> We recommend that you start using code scanning with default setup.

**How.**

```bash
gh api repos/OWNER/REPO/code-scanning/default-setup              # "state": "not-configured" | "configured"
gh api -X PATCH repos/OWNER/REPO/code-scanning/default-setup -f state=configured
```

**When NOT to apply.** Repositories that need a custom build for a
compiled language, a custom query suite, or a custom schedule use advanced
setup (a CodeQL workflow) instead; enabling default setup disables an
existing CodeQL workflow. Repositories with no CodeQL-supported language
gain nothing, though leaving it enabled costs no Actions minutes.
