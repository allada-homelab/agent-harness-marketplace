---
type: Best-Practice Rule
title: Scan dependencies with `govulncheck` in CI
description: Scan dependencies and stdlib for known vulnerabilities in CI with pinned `govulncheck`; call-graph reachability keeps the findings actionable.
tags: [supply-chain, ci, dependencies]
x-bp-when: ci
generated: {by: "process:defect-fix", at: "2026-12-21T04:32:00.119505Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:32:00.119505Z", x-bp-against: "govulncheck v1.11.0"}
sources:
  - {id: "govulncheck-tags", resource: "https://go.googlesource.com/vuln"}
---

**What.** Run `golang.org/x/vuln/cmd/govulncheck` over the module in CI, next
to the GO-016 gate, pinned via `go tool govulncheck ./...` (GO-029) or a
pinned module version (`@v1.x.y`) — never `@latest`. It checks your dependency
graph *and* the standard library of the toolchain you build with against the
Go vulnerability database at `vuln.go.dev`, and exits non-zero when it finds
something that reaches your code.

**Why.** A transitive dependency that `go mod tidy` (GO-015) pulled in ships a
known CVE, and nothing in `go build`, `go vet`, or `staticcheck` notices — the
vulnerable code links into your binary silently and stays there until someone
happens to read a security bulletin. What makes `govulncheck` worth *gating*
on, rather than one more advisory feed, is symbol-level reachability: per
[go.dev/security/vuln](https://go.dev/security/vuln/), it only surfaces
vulnerabilities whose vulnerable symbols are transitively called by your code.
Lockfile-only scanners flag every advisory touching any version anywhere in the
graph until teams ignore the noise; `govulncheck` keeps the signal actionable.
CI vulnerability scanning is a convention across this library —
[`python-best-practices`](../../../python-best-practices/SKILL.md) gates on
`pip-audit`, [`uv-best-practices`](../../../uv-best-practices/SKILL.md) on
`uv audit`; Go's equivalent is `govulncheck`.

**How.**

```bash
# Preferred (Go 1.24+, pinned in go.mod / tools.mod per GO-029):
go tool govulncheck ./...

# Or pinned explicitly in CI (never @latest):
go run golang.org/x/vuln/cmd/govulncheck@v1.11.0 ./...
# v1.11.0's go.mod declares go 1.26.0
```

`govulncheck -mode binary ./bin/server` scans a built artifact instead of
source. Note the exit-code carve-out: with `-format json`, `-format sarif`, or
`-format openvex` it exits 0 *regardless* of what it found — if you emit SARIF
for code scanning, keep a plain `govulncheck ./...` run as the actual gate.

**When NOT to apply.** Air-gapped or network-restricted CI can't reach the
default database; `-db` accepts an `http://`, `https://`, or `file://` URL for
any host implementing the [database spec](https://go.dev/security/vuln/database),
so mirror `vuln.go.dev/vulndb.zip` and point at it, or move the scan to a
runner that has egress — don't leave the gate silently green. Know the
documented limits before treating a clean run as a clearance: calls made
through `reflect` are invisible to static analysis, function-pointer and
interface calls are analyzed conservatively, binaries carry no call graph so
`-mode binary` cannot narrow findings the same way, and there is no built-in
suppression list — an accepted risk is handled by upgrading or by policy
outside the tool.
