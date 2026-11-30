---
type: Best-Practice Rule
title: One dependency bot (Dependabot or Renovate) maintains every pin, with a cooldown and no auto-merge
description: Use one dependency bot (Dependabot or Renovate) across every ecosystem in the repo with a cooldown and no auto-merge.
tags: [dependencies, supply-chain, pinning]
x-bp-when: dependabot
---

**What.** Configure **one** dependency-update bot — either Dependabot
(`.github/dependabot.yml`) or Renovate (`renovate.json`) — to maintain every
ecosystem pin in the repository (application lockfiles, `github-actions`,
`pre-commit`, `docker`, `devcontainers`, `gomod`, `cargo`, `npm`, `uv`),
with a release cooldown on version bumps and no blind auto-merge.

**Why.** Running two bots against the same repo creates duplicate PRs,
conflicting lockfile rebases, and split policies. A cooldown (e.g. 7 days)
gives upstream registries time to yank or flag compromised releases before
a routine version-bump PR proposes them; security updates bypass the
cooldown by design so CVE fixes are not delayed.
Source: https://docs.github.com/en/code-security/reference/supply-chain-security/dependabot-options-reference.md

> Defines a **cooldown period** for dependency updates, allowing updates to be delayed for a configurable number of days. The `cooldown` option is only available for *version* updates, not *security* updates.

**How.** Example `.github/dependabot.yml` covering multiple ecosystems
(keep only the entries the repository actually uses):

```yaml
# One bot maintains every pin; no auto-merge so every bump is reviewed.
version: 2
updates:
  - package-ecosystem: "github-actions"
    directory: "/"
    schedule: { interval: "weekly" }
    cooldown: { default-days: 7 }
    groups:
      actions: { patterns: ["*"] }

  - package-ecosystem: "pre-commit"
    directory: "/"
    schedule: { interval: "weekly" }
    cooldown: { default-days: 7 }
    groups:
      pre-commit-hooks: { patterns: ["*"] }

  - package-ecosystem: "docker"
    directory: "/"
    schedule: { interval: "weekly" }
    cooldown: { default-days: 7 }

  - package-ecosystem: "devcontainers"
    directory: "/"
    schedule: { interval: "monthly" }
    cooldown: { default-days: 7 }

  # Include the language ecosystem(s) present in the repo: uv, gomod, cargo, npm, etc.
  - package-ecosystem: "uv"
    directory: "/"
    schedule: { interval: "weekly" }
    cooldown: { default-days: 7 }
    groups:
      minor-and-patch:
        update-types: ["minor", "patch"]
```

When a repository relies heavily on container image digest updates
([DOCKER-002](../../../containers-best-practices/references/dockerfile/DOCKER-002--pin-base-image-digest.md)),
`devcontainer-lock.json`
([DEVC-021](../../../containers-best-practices/references/devcontainer/DEVC-021--devcontainer-lock-file.md)),
PEP 723 inline script dependencies, or custom regex managers that Dependabot
does not update, standardize on **Renovate** alone (`minimumReleaseAge: "7 days"`,
`automerge: false`) instead of running both bots:

```json
{
  "$schema": "https://docs.renovatebot.com/renovate-schema.json",
  "extends": ["config:best-practices"],
  "minimumReleaseAge": "7 days",
  "automerge": false
}
```

For Python projects using `uv`, pinning repo CLIs in `[dependency-groups]`
lets the bot update them alongside app dependencies (see
[UVP-040](../../../uv-best-practices/references/tools/UVP-040--tool-install-vs-groups.md)):

```toml
[dependency-groups]
dev = ["pre-commit>=4.6.2", "rust-just>=1.58.0", "ruff>=0.17.3"]
```

**When NOT to apply.** An air-gapped repository or an internal mirror with
no outbound bot access cannot run hosted Dependabot/Renovate; run scheduled
internal update jobs with an equivalent cooldown policy instead.
