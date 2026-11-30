---
type: Best-Practice Rule
title: Scan the built image in CI and fail the job on severity
description: Scan the built image in CI and fail on severity (`trivy image --exit-code 1 --severity CRITICAL,HIGH --ignore-unfixed <digest>`); Trivy exits 0 on findings by default.
tags: [supply-chain, ci, dependencies]
x-bp-when: ci-build
---

**What.** After the build and before the push or deploy, scan the image
you just built and fail the job on findings at or above a chosen severity.
With Trivy that's `--exit-code 1` plus `--severity`. Scan the digest you're
about to ship, not a tag.

**Why.** A scan that only reports doesn't block anything: "By default,
Trivy exits with code 0 even when security issues are detected. Use the
`--exit-code` option if you want to exit with a non-zero exit code." A
pipeline with a bare `trivy image` step is green on every CVE. SEC-021
pins the scanner itself; this rule makes its result gate the release.
Checked live (Trivy 0.69.3, pinned by digest): `alpine:3.15.0` gave
`Total: 15 (HIGH: 14, CRITICAL: 1)` and rc=1; `alpine:3.22` gave rc=0.

**How.**

```bash
# fail on fixable HIGH/CRITICAL in the image about to ship
trivy image --exit-code 1 --severity CRITICAL,HIGH --ignore-unfixed \
  ghcr.io/org/app@sha256:...
```

Run the scanner image or action pinned per SEC-021. `--ignore-unfixed`
("display only fixed vulnerabilities") keeps the gate on findings a
rebuild or bump can actually clear.

Cite: [Trivy — exit code](https://trivy.dev/docs/latest/configuration/others/#exit-code),
[Trivy — filtering](https://trivy.dev/docs/latest/configuration/filtering/).

**When NOT to apply.** Scheduled rescans of images already in production
should report and open issues rather than fail a build nobody is waiting
on. A finding you've triaged as not exploitable belongs in the scanner's
ignore file (`.trivyignore`) with a reason, not in a lower threshold.
Don't gate a security hotfix on unrelated pre-existing findings; ship it,
then fix those.
