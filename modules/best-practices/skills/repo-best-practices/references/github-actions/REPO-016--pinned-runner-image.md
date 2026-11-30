---
type: Best-Practice Rule
title: Pin `runs-on` to a versioned runner image, not `-latest`
description: Pin `runs-on` to a versioned runner image (`ubuntu-24.04`), not `ubuntu-latest`; `-latest` migrates over 1–2 months and changes your toolchain without a commit.
tags: [pinning, reproducibility, ci]
x-bp-when: github-actions
---

**What.** Write `runs-on: ubuntu-24.04` (or the versioned `macos-` /
`windows-` equivalent) instead of `ubuntu-latest`. Upgrade the runner pin
in a reviewed PR before the image nears deprecation.

**Why.** `-latest` is a moving label whose rollout happens gradually over
1–2 months. During a migration window, the same commit can run on two
different OS releases with different glibc, OpenSSL, or preinstalled tools,
causing nondeterministic CI breakage with no commit diff to blame. GitHub's
runner-images docs explicitly advise pinning a specific OS version to avoid
unwanted migrations.

**How.**

```yaml
jobs:
  check:
    runs-on: ubuntu-24.04   # bump deliberately in a PR before image deprecation
```

**When NOT to apply.** A dedicated canary job whose purpose is testing
against the newest runner OS, or a job that executes exclusively inside a
pinned container image where host userland does not affect the build.
Pinned images are eventually deprecated (GitHub typically supports the
latest two OS versions), so track deprecation notices.
