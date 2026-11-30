---
type: Best-Practice Rule
title: Commit `go.mod` and `go.sum`; make all dependency changes via `go` commands
description: Commit `go.mod` and `go.sum`; make all changes via `go` commands, run `go mod tidy` and `go mod verify`, and control `GOTOOLCHAIN` in CI.
tags: [dependencies, lockfile, reproducibility]
---

**What.** `go.mod` (version graph, `go` / `toolchain` directives, and `require`
blocks) and `go.sum` (expected module hashes) are source and go in the
repository. Change them only through Go commands (`go get pkg@version`, `go mod
tidy`), never hand-edits, and verify module integrity in CI with `go mod
verify`. Manage Go-based CLI tools via `tool` directives (GO-029), and fetch
private modules in containers via BuildKit secrets/SSH mounts (see
[GOC-006](../../../containers-best-practices/references/go/GOC-006--private-go-modules.md)).

**Why.** With `go.sum` committed and `go mod verify` checked, builds are
reproducible and tamper-evident — a swapped or re-published module version
fails hash verification at download time, and `GOPROXY` MITM is detected. If
`go.mod`/`go.sum` are regenerated per environment or refreshed casually (e.g.
`go get -u ./...` inside CI), two environments silently resolve different
versions — the kind of drift that ships untested code and only explodes in
prod. Pinning `GOTOOLCHAIN=local` in hermetic CI (or committing an explicit
`toolchain go1.26.x` line) prevents unexpected background toolchain downloads.

**How.**

```bash
go get github.com/google/uuid@v1.6.0     # add or pin a dependency via tooling
go mod tidy                              # reconcile go.mod/go.sum with imports
go mod verify                            # verify downloaded modules match go.sum
git add go.mod go.sum && git commit -m "chore: pin google/uuid v1.6.0"
```

In CI, ensure `go.mod` / `go.sum` are clean and prevent silent toolchain drift:

```bash
GOTOOLCHAIN=local go mod verify
go mod tidy -diff                        # Go 1.23+: exits non-zero if go.mod/go.sum drift
```

**When NOT to apply.** Throwaway scripts that never build in CI can skip the
ceremony. For anything built by CI or shipped, commit both files — libraries
and applications alike. Since Go 1.17, module graph pruning means `go.mod`
lists direct requirements plus the indirect ones needed to build the module's
own packages and tests, so an `// indirect` block is expected in both.
Vendored code (`go mod vendor`) moves the pin into `vendor/`, but `go.mod` and
`go.sum` are still committed alongside it.
