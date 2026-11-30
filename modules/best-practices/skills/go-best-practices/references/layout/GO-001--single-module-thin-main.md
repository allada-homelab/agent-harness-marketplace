---
type: Best-Practice Rule
title: One Go module per repo; `go.mod` at the repo root; keep `main()` a thin wrapper
description: One Go module per repo; `go.mod` at the repo root, module path = canonical import path; keep `main()` a thin wrapper over a testable `run(ctx) error`.
tags: [workspaces, testing]
---

**What.** Give every repo exactly one `go.mod` at the repository root, with the
module path set to the repo's canonical import path (`module
github.com/acme/widget`). Don't create nested modules for internal packages.
In binaries, keep `main()` minimal — parse top-level entry concerns, call a
testable `run(ctx) error`, and exit non-zero on error. On Go 1.25+, drop
`go.uber.org/automaxprocs` blank imports; the runtime tracks container CPU
quotas natively (see
[GOC-005](../../../containers-best-practices/references/go/GOC-005--gomaxprocs-gomemlimit.md)).

**Why.** A single root module is the shape every Go tool assumes: `go build
./...`, `go test ./...`, vet, and linters all discover the module from the
file's position in the tree, and nested modules force `replace` directives and
surprise tooling. The `main()`/`run()` split is what makes a service testable:
`run()` can be called by tests with a canceled `t.Context()` and a real
`httptest` server, while a fat `main()` calling `os.Exit` directly is
untestable by construction.

**How.**

```go
// go.mod (repo root)
module github.com/acme/widget

go 1.26
```

```go
// cmd/server/main.go
package main

import (
	"context"
	"fmt"
	"os"
)

func main() {
	if err := run(context.Background()); err != nil {
		fmt.Fprintf(os.Stderr, "server: %v\n", err)
		os.Exit(1)
	}
}

func run(ctx context.Context) error {
	// Wire signal.NotifyContext + graceful srv.Shutdown per GO-020,
	// construct dependencies, and return any fatal startup or drain error.
	return nil
}
```

Wire signal handling and graceful server drain inside `run(ctx)` per GO-020 so
tests can drive the full server lifecycle by canceling `ctx`.

**When NOT to apply.** The standard exception is a monorepo with genuinely
distinct release cadences or teams — Go workspaces (`go.work`) give tooling a
single "module set" while keeping separate modules. If you don't need a
workspace, don't add one; one module is the default. Tiny throwaway `package
main` utilities can skip the `run()` ceremony, but any service or non-trivial
CLI earns it.
