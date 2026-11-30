---
type: Best-Practice Rule
title: "Run the race detector in CI: `go test -race ./...`"
description: Gate CI on `go test -race` over all packages; the race detector is the only tool that finds data races, and a green run is evidence, not proof.
tags: [testing, ci, concurrency]
---

**What.** Gate CI on `go test -race ./...`, at minimum on every merge to the
default branch, alongside the GO-016 vet/linter gate. `-race` builds the
test binary with the race detector instrumented in; it reports the conflicting
accesses (with both goroutine stacks) for data races that actually occur while
the tests run.

**Why.** A data race in Go isn't a benign interleaving — it's undefined
behavior. Multi-word values (interfaces, slice headers, `string`) tear into a
mix of old and new halves, and concurrent map access trips the runtime's own
check: `fatal error: concurrent map writes`, which is *not* recoverable and
takes the whole process down in production, under load, at 3am. Nothing static
catches these: `go vet` and `staticcheck` (GO-016) reason inside one goroutine,
while the two racing accesses usually live in two innocuous-looking functions
that only meet at runtime — a map cached behind a handler, a struct field a
background worker mutates (GO-008), a package-level variable a `t.Parallel()`
subtest reads (GO-017). Races also hide at laptop concurrency and appear at
production concurrency, so "it passed locally" carries no information. `-race`
is the one tool that finds them, and it finds them in the suite you already run.

**How.**

```bash
go test -race ./...    # CI gate: non-zero exit on any detected race
```

The same flag works on the other build modes when you want to drive a real
workload rather than tests: `go build -race ./cmd/server`, `go run -race .`.

**When NOT to apply.** Instrumentation is not free — per the [race detector
docs](https://go.dev/doc/articles/race_detector), memory usage may increase by
5–10x and execution time by 2–20x. A very large suite can run `-race` nightly
or over the concurrency-carrying subset (`go test -race ./internal/queue/...`)
instead of on every push — but never nowhere. It needs cgo enabled and (off
Darwin) a C compiler, and supports a fixed platform list only: linux/amd64,
linux/ppc64le, linux/arm64, linux/s390x, linux/loong64, freebsd/amd64,
netbsd/amd64, darwin/amd64, darwin/arm64, windows/amd64 — a runner on any other
target simply can't run it. Most important: the detector only finds races on
code paths that *execute*, so a green `-race` run is evidence, never proof of
race-freedom; your coverage bounds what it can possibly see.
