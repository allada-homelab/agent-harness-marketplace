---
type: Best-Practice Rule
title: Protect the default branch with Repository Rulesets
description: Protect the default branch with Repository Rulesets requiring pull requests, status checks, code-owner approval, and blocking force-pushes and deletions.
tags: [code-review, permissions]
x-bp-when: github-hosted
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:00.352311Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:00.352311Z", x-bp-against: "GitHub docs About rulesets"}
sources:
  - {id: "about-rulesets", resource: "https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets"}
---

**What.** Protect the default branch (and release branches/tags) with
GitHub **Repository Rulesets** enforcing pull requests before merge,
required status checks, code-owner approval ([REPO-008](../hooks-and-bots/REPO-008--codeowners-review-routing.md)),
and blocking force-pushes and branch deletion.

**Why.** `CODEOWNERS`, `zizmor`, secret scanning, and CI tests are only
advisory if anyone with write access can push directly to `main` or
force-push over history. Repository Rulesets work alongside legacy branch
protection rules (all applicable rules are enforced), support layering across branches and tags (e.g., protecting
`v*` release tags from deletion/repointing), and have explicit bypass audit
trails.

**How.** Settings → Rules → Rulesets → New branch ruleset (targeting
`~DEFAULT_BRANCH`), enabling:

- Restrict deletions
- Block force pushes
- Require a pull request before merging (with **Require review from Code Owners** enabled and **Dismiss stale pull request approvals when new commits are pushed**)
- Require status checks to pass (listing your required CI jobs, e.g. `check`)

Verify or inspect via `gh`:

```bash
gh api repos/OWNER/REPO/rulesets --jq '.[] | {name, enforcement, target}'
```

Create a matching tag ruleset targeting `refs/tags/v*` with **Restrict
deletions** and **Restrict updates** so published release tags cannot be
repointed.

**When NOT to apply.** Repositories not hosted on GitHub (use the
equivalent protected-branch rules in GitLab/Bitbucket/Forgejo). Solo
repositories without a second reviewer can require PRs + required status
checks + no force-push while setting required approving reviews to `0`.
