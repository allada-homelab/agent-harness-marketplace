---
type: Best-Practice Rule
title: Enforce `gofmt` + `go vet ./...` in pre-commit and CI; add `staticcheck` or `golangci-lint`
description: Enforce `gofmt` + `go vet` over all packages in pre-commit and CI; add `staticcheck` or `golangci-lint` v2 and run `go fix` for modernization.
tags: [linting, formatting, ci]
---

**What.** `gofmt` over every file, plus `go vet ./...`, is the baseline gate
for any Go project. Add one deeper static analyzer — `staticcheck`, or
`golangci-lint` v2 (which bundles `staticcheck` and more under `version: "2"`
config) — and pin the analyzer version (via GO-029 `go tool` or an explicit CI
version pin, never `@latest`). Use `go fix ./...` periodically to apply
toolchain-provided modernization analyzers cleanly.

**Why.** `gofmt` is deterministic formatting — unformatted code means every PR
carries pre-existing noise and the diff is impossible to review line-by-line.
`go vet`'s standard analyzers catch genuine bugs tests often won't: `printf`
verb mismatches, `copylocks` (copying a value that holds a mutex), `lostcancel`
(a `context.WithCancel` whose cancel is never called — one blocking call and
you leak the goroutine, GO-008), unreachable code, and bad struct tags.
`staticcheck` / `golangci-lint` add a long tail (misused `errors.New`,
`nil` derefs, `containedctx` for GO-007, `sqlclosecheck` / `rowserrcheck` for
GO-035). Enforcing them in CI means the gate runs on every merge, not just one
person's laptop.

**How.**

```bash
# CI / pre-commit — fail on unformatted files:
test -z "$(gofmt -l .)"
go vet ./...
golangci-lint run ./...   # or: go tool staticcheck ./...
```

Minimal `.golangci.yml` (v2 schema):

```yaml
version: "2"
linters:
  default: standard
  enable:
    - errcheck
    - govet
    - staticcheck
    - rowserrcheck
    - sqlclosecheck
    - containedctx
```

**When NOT to apply.** `gofmt` has no meaningful exception because its output
is the canonical Go format. On a legacy codebase the full analyzer tail can be
noisy — run `go vet` unconditionally, and adopt `golangci-lint` / `staticcheck`
incrementally (e.g. `--new-from-rev=origin/main` while triaging). Generated
files carrying `// Code generated ... DO NOT EDIT.` are excluded by default.
