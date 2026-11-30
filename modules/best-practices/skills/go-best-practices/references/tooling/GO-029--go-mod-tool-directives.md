---
type: Best-Practice Rule
title: Track dev and build tools with `go.mod` `tool` directives (`go get -tool` / `go tool`)
description: Track dev/build tools with `go.mod` `tool` directives (`go get -tool` / `go tool`) instead of `tools.go` or `@latest`; isolate tools in `tools.mod` for libraries.
tags: [dependencies, pinning]
x-bp-requires: go>=1.24
---

**What.** Declare Go-based developer and CI tools (`govulncheck`,
`staticcheck`, `stringer`, `mockgen`, `sqlc`) with `go get -tool <pkg>@<ver>`
and invoke them with `go tool <name>` instead of maintaining a `//go:build
tools` `tools.go` file or running unpinned `go install ...@latest`. In
published libraries, put tools in a separate `-modfile=tools.mod` (or
`tools/go.mod`) so tool dependencies do not enter downstream module graphs.

**Why.** `go install ...@latest` breaks reproducible CI builds whenever a tool
releases a breaking change or new lint rule overnight. The legacy `tools.go`
blank-import hack forced dummy build-tagged Go files and still required extra
scripts to build from the pinned version. Go 1.24's first-class `tool`
directive pins exact versions and checksums in `go.mod`/`go.sum`, caches the
compiled tool binary automatically, and lets every developer and CI job run
the exact same binary with `go tool <name>`.

**How.**

```bash
# In an application module:
go get -tool golang.org/x/vuln/cmd/govulncheck@v1.1.4
go tool govulncheck ./...
```

```go
// go.mod (managed by `go get -tool`)
tool golang.org/x/vuln/cmd/govulncheck
```

In a reusable library module, keep tool dependencies out of your root `go.mod`
so consumers never inherit them:

```bash
go mod init -modfile=tools.mod example.com/mylib/tools
go get -modfile=tools.mod -tool golang.org/x/vuln/cmd/govulncheck@v1.1.4
go tool -modfile=tools.mod govulncheck ./...
```

**When NOT to apply.** Heavy tools with huge transitive dependency trees (such
as `golangci-lint`) can bloat `go.mod` or conflict with app dependencies; use
`-modfile=tools.mod` or install their official version-pinned release binary
in CI. Non-Go tools (`buf`, `protoc`) are outside Go modules and should be
pinned by your container image or CI setup action.
