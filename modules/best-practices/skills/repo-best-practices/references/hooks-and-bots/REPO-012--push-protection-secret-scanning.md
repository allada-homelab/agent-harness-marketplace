---
type: Best-Practice Rule
title: Turn on GitHub secret scanning push protection
description: Turn on GitHub secret scanning push protection for server-side blocking of commits containing secrets.
tags: [secrets]
x-bp-when: github-hosted
---

**What.** On a GitHub-hosted repository, enable secret scanning and
**push protection** for the repository. GitHub then rejects any push,
web-UI commit, file upload, or REST API write that contains a detected
secret, and records an alert whenever a contributor bypasses the block.

**Why.** [REPO-004](REPO-004--repo-secret-scanning.md)'s commit-time hook runs only where someone
installed it, and `git commit --no-verify` skips it; a CI scan finds the
secret only after it already landed on the server. Push protection is the
server-side gate between those two: nothing on a developer's machine can
silently bypass it, and any override requires a stated reason and emits an
audit alert. Repository push protection is off by default; it is free for
public repositories, while private and internal repos need GitHub Secret
Protection.
Source: https://docs.github.com/en/code-security/concepts/secret-security/push-protection.md

> Rather than alerting you to credential leaks after the fact, push protection blocks pushes that contain secrets *before* they reach your repository.

**How.** Settings → Advanced Security → Secret Protection → Push
protection → Enable, or:

```bash
gh api repos/OWNER/REPO --jq .security_and_analysis    # check the current status
gh api -X PATCH repos/OWNER/REPO \
  -f 'security_and_analysis[secret_scanning][status]=enabled' \
  -f 'security_and_analysis[secret_scanning_push_protection][status]=enabled'
```

**When NOT to apply.** Repositories not hosted on GitHub. It complements
[REPO-004](REPO-004--repo-secret-scanning.md) and does not replace it: push protection only matches
GitHub's supported secret patterns, whereas local hooks stop custom
credentials before they enter local history.
