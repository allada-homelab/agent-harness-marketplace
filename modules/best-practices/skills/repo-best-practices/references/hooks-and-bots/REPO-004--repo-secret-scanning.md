---
type: Best-Practice Rule
title: Secret-scan the repo itself (detect-secrets with a baseline, gitleaks, or trufflehog)
description: Secret-scan the repo itself (gitleaks, detect-secrets, or trufflehog) on staged commits locally and on PR ranges + scheduled full history in CI.
tags: [secrets, ci]
---

**What.** Scan in two places: a local pre-commit hook checks staged diffs
before a secret ever enters a commit, and CI scans PR commit ranges on
every pull request plus the full git history on a schedule (or on pushes to
`main`), with deliberate false positives recorded in `.gitleaksignore` or
`.gitleaks.toml`.

**Why.** Code linters and SAST tools catch code patterns, not literal API
keys or private keys; rotating a leaked credential after it hits a remote
(and gets mirrored) is far costlier than blocking it pre-commit. The stock
`gitleaks` pre-commit hook only inspects `--staged` changes, so running
`pre-commit run --all-files` on a clean CI checkout scans zero commits and
silently passes even when a secret was committed with `--no-verify`. Pair
this client/CI check with server-side GitHub push protection
([REPO-012](REPO-012--push-protection-secret-scanning.md)).
Source: https://github.com/gitleaks/gitleaks/blob/v8.30.1/README.md

> Gitleaks is a tool for **detecting** secrets like passwords, API keys, and tokens in git repos, files, and whatever else you wanna throw at it via `stdin`.

> The `git` command lets you scan local git repos. Under the hood, gitleaks uses the `git log -p` command to scan patches.

**How.** In `.pre-commit-config.yaml` (REPO-001):

```yaml
  # Secret scanning (REPO-004): staged changes on commit + full history in manual/CI stage.
  - repo: https://github.com/gitleaks/gitleaks
    rev: 83d9cd684c87d95d656c1458ef04895a7f1cbd8e  # frozen: v8.30.1
    hooks:
      - id: gitleaks
      - id: gitleaks
        alias: gitleaks-history
        name: Detect hardcoded secrets (git history)
        entry: gitleaks git --redact --verbose
        stages: [manual]
```

In CI, scan the PR commit range on pull requests (fast on large repos) and
the full history on `schedule:` / pushes to `main`:

```yaml
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1  # v7.0.1
        with:
          persist-credentials: false
          fetch-depth: 0
      # On PRs, scan only commits introduced by the PR; on push/schedule, scan full history.
      - name: Scan commits for secrets
        env:
          EVENT_NAME: ${{ github.event_name }}
          BASE_SHA: ${{ github.event.pull_request.base.sha }}
          HEAD_SHA: ${{ github.event.pull_request.head.sha }}
        run: |
          if [ "$EVENT_NAME" = "pull_request" ]; then
            gitleaks git --redact --verbose --log-opts="${BASE_SHA}..${HEAD_SHA}"
          else
            gitleaks git --redact --verbose
          fi
```

Record reviewed false positives (e.g., synthetic test fixtures) by
fingerprint in `.gitleaksignore` or scoped path allowlists in
`.gitleaks.toml` — never by disabling the hook globally. Install the local
hook with `pre-commit install`.

**When NOT to apply.** Never skip secret scanning entirely; even repos
whose production credentials are injected only at deploy time routinely
receive accidental developer tokens, SSH keys, or `.env` dumps. On huge
monorepos where full-history scans time out, limit PR scans to the PR
commit range and run full-history scans on a nightly schedule.
