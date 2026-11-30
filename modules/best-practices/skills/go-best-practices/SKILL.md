---
name: go-best-practices
description: Use when working with Go code — .go files, go.mod, go.sum, go.work, go test / vet / fix / tool / staticcheck / golangci-lint / govulncheck, package layout, errors.Is / errors.AsType and %w, context, goroutines, sync.WaitGroup.Go and errgroup, iter.Seq, log/slog, net/http servers, CrossOriginProtection, graceful shutdown, database/sql, os.Root, fuzzing, synctest, t.Context(), or omitzero. Covers the GO- rule family. Container packaging lives in containers-best-practices, gRPC rules in grpc-best-practices.
user-invocable: false
---

# Go best practices

A curated rule set for writing Go. Each rule has a stable ID and a
one-line summary. Full **What / Why / How / When NOT to apply** entries
live in `./references/`.

This skill is language-level Go. Container packaging rules live in
[`containers-best-practices`](../containers-best-practices/SKILL.md);
gRPC protocol and service rules live in
[`grpc-best-practices`](../grpc-best-practices/SKILL.md).

## Start here — read `./references/`, not just the rule index

The rule index below is a **map, not the full guidance** — one-line summaries
omit critical caveats, Go version floors, and real footguns.

1. **Applying or auditing any rule:** Open the matching `./references/` file
   (`layout.md`, `errors.md`, `concurrency.md`, `http.md`, `security.md`,
   `testing.md`, `tooling.md`) and read the full **What / Why / How / When NOT
   to apply** entry before editing code — never guess idioms or exceptions from
   the one-line summary alone.
2. **Checking applicability and version floors:** Run the `## Applicability`
   checks once for tagged rules, and compare every `_(requires go>=...)_` floor
   against the repo's `go` directive in `go.mod`.
3. **Explaining changes:** Cite the stable rule ID (e.g., `GO-004`, `GO-020`).

## When to apply this skill

Activate when any of these are true:

- A `.go` file, `go.mod`, `go.sum`, or `go.work` is in context.
- The user mentions Go modules, `tool` directives, package layout, error handling, `context`, goroutines/channels, `net/http`, `database/sql`, `log/slog`, `iter.Seq`, `os.Root`, Go testing (`synctest`, fuzzing, `-race`), or Go linting/vetting tools (`gofmt`, `go vet`, `go fix`, `staticcheck`, `golangci-lint`, `govulncheck`).
- The user asks to review, fix, or write Go code, or to set up a Go project or CI gate.
- The user references a `GO-` rule ID.

## Coverage

Topics the rule index and `./references/` cover, for matching against the task at hand:

- **Layout & API design (`layout.md`)** — root `go.mod`, thin `main()` / testable `run(ctx)`, `internal/` boundaries, package naming, `iter.Seq`/`iter.Seq2` iterators, JSON `omitzero`, consumer-defined interfaces vs concrete return types.
- **Error handling (`errors.md`)** — `%w` wrapping and `errors.Join`, `errors.Is` / `errors.AsType`, returning errors over `panic`/`os.Exit`, preserving deferred close/commit errors on writes.
- **Concurrency & context (`concurrency.md`)** — `ctx` as first parameter and `context.WithoutCancel`, bounding goroutine lifetimes, `errgroup.WithContext` without shadowing `ctx`, `sync.WaitGroup.Go`.
- **HTTP (`http.md`)** — `http.Server` timeouts and `http.ResponseController`, reused outbound `*http.Client` with body draining, graceful SIGINT/SIGTERM shutdown, `http.ServeMux` method/wildcard patterns, `http.MaxBytesReader` + strict JSON decoding, `http.CrossOriginProtection` CSRF defense.
- **Security & SQL (`security.md`)** — parameterized SQL, `html/template` escaping, `crypto/rand` vs `math/rand/v2`, `os.Root` path confinement, `database/sql` row/pool hygiene.
- **Testing (`testing.md`)** — table-driven subtests and `t.Helper()`, `go test -race`, `testing/slogtest`, `t.Context()`, `f.Fuzz` and committed corpora, `testing/synctest`, `t.TempDir()`/`t.Setenv()`/`t.Chdir()`.
- **Tooling, modules & logging (`tooling.md`)** — `go.mod`/`go.sum` hygiene and `go mod verify`, `gofmt`/`go vet`/`go fix`/`golangci-lint`, `govulncheck`, `go.mod` `tool` directives, `log/slog` structured logging.

## Applicability

Rules with no `when:` tag apply to any Go repository. A tagged rule applies
only when its tag's check matches the repository. To audit a repo, run each
check once, then read the untagged rules plus the rules whose tag matched.

| Tag | Applies when | Detect |
|---|---|---|
| `http-server` | The repo serves HTTP with `net/http` | `git grep -lE 'http\.(Server\|ListenAndServe\|NewServeMux\|HandleFunc\|Handler)' -- '*.go'` |
| `http-client` | The repo makes outbound HTTP requests | `git grep -lE 'http\.(Client\|DefaultClient\|NewRequestWithContext\|Get\|Post)\b' -- '*.go'` |
| `sql` | The repo uses `database/sql` or `pgx` | `git grep -lE '"database/sql"\|github\.com/jackc/pgx' -- '*.go'` |
| `html` | The repo renders HTML templates | `git grep -lE '"(html\|text)/template"' -- '*.go'` |
| `slog` | The repo defines custom `slog.Handler` implementations | `git grep -lE 'slog\.Handler\b' -- '*.go'` |
| `binary` | The repo builds one or more `package main` binaries | `git grep -lE '^package[[:space:]]+main\b' -- '*.go'` |
| `ci` | The repo has CI workflow or task-runner files | `git ls-files \| grep -E '^(\.github/workflows/\|\.gitlab-ci\.yml$\|Makefile$\|justfile$)'` |

Last checked on 2026-11-30 against Go 1.24–1.26 standard library docs (`go.dev/doc/go1.24`, `go1.25`, `go1.26`), `golang.org/x/sync/errgroup`, `golang.org/x/vuln/cmd/govulncheck`, and `golangci-lint` v2.

## Rules — Layout

See [`references/layout.md`](./references/layout.md).

- **GO-001** — One Go module per repo; `go.mod` at the repo root, module path = canonical import path; keep `main()` a thin wrapper over a testable `run(ctx) error`.
- **GO-002** — Put private implementation under `internal/`; only public API lives above it.
- **GO-003** — Name the package after its directory; no `util`/`common`/`helpers` grab-bags.
- **GO-022** — Expose iteration as `iter.Seq`/`iter.Seq2` (range-over-func), not channels or callbacks; return as soon as `yield` returns false.
- **GO-033** — Use `omitzero` instead of `omitempty` for struct and `time.Time` JSON fields. _(requires go>=1.24)_
- **GO-034** — Accept small consumer-defined interfaces; return concrete structs.

## Rules — Errors

See [`references/errors.md`](./references/errors.md).

- **GO-004** — Wrap errors with `%w` (and combine independent errors with `errors.Join`) to preserve the cause for `errors.Is`/`errors.AsType`.
- **GO-005** — Match with `errors.Is` / `errors.AsType`, never `==` (fall back to `errors.As` on Go < 1.26). _(requires go>=1.26)_
- **GO-006** — Return errors, don't `panic`/`os.Exit` in reusable code; recover only at a process boundary.
- **GO-036** — Don't drop `defer` close or commit errors on writes; combine primary and cleanup errors with `errors.Join`.

## Rules — Concurrency & context

See [`references/concurrency.md`](./references/concurrency.md).

- **GO-007** — Pass `context.Context` as the first parameter of blocking/I-O functions; never store it in a struct field; use `context.WithoutCancel` + timeout for detached cleanup.
- **GO-008** — Bound every goroutine's lifetime with a cancelable `ctx` and wait for exit (`WaitGroup`/`errgroup`/channel) — a goroutine without both is a leak.
- **GO-009** — Use `golang.org/x/sync/errgroup` for fan-out that cancels on first error, and never shadow `ctx` with `errgroup.WithContext`.
- **GO-031** — Use `sync.WaitGroup.Go` instead of manual `wg.Add(1)` / `defer wg.Done()`. _(requires go>=1.25)_

## Rules — HTTP (stdlib net/http)

See [`references/http.md`](./references/http.md).

- **GO-010** — Set `ReadHeaderTimeout`/`ReadTimeout`/`WriteTimeout`/`IdleTimeout` on `http.Server`; use `http.TimeoutHandler` for bounded non-streaming handlers and `http.ResponseController` for per-route overrides. _(when: http-server)_
- **GO-011** — Outbound HTTP: reuse `*http.Client`, carry context, set timeouts, tune `MaxIdleConnsPerHost`, and drain/close `resp.Body`. _(when: http-client)_
- **GO-020** — Shut down `http.Server` gracefully on SIGINT/SIGTERM via `signal.NotifyContext` + `srv.Shutdown`; treat `http.ErrServerClosed` as the clean sentinel. _(when: http-server)_
- **GO-021** — Route with `http.ServeMux` patterns (`"GET /items/{id}"`, `{path...}`, `{$}`) and `r.PathValue`; the module's `go` line must be 1.22+ or patterns silently 404. _(when: http-server)_
- **GO-027** — Cap request bodies with `http.MaxBytesReader` before reading them; map `*http.MaxBytesError` to 413 and reject trailing JSON garbage. _(when: http-server)_
- **GO-032** — Defend cookie-authenticated endpoints against CSRF with `http.CrossOriginProtection`. _(when: http-server)_ _(requires go>=1.25)_

## Rules — Security & SQL

See [`references/security.md`](./references/security.md).

- **GO-012** — Never build SQL by concatenation or `fmt.Sprintf` — use parameterized placeholders. _(when: sql)_
- **GO-013** — Escape untrusted HTML with `html/template`, never `text/template`. _(when: html)_
- **GO-014** — Use `crypto/rand` for secrets, tokens, and password material; `math/rand/v2` is not a security RNG.
- **GO-026** — Open externally supplied file names through `os.OpenRoot`/`os.Root` (and `http.FileServerFS(root.FS())`), not `filepath.Join` + `os.Open`. _(requires go>=1.24)_
- **GO-035** — Enforce `database/sql` hygiene: `defer rows.Close()`, check `rows.Err()`, and configure connection pool limits/lifetimes. _(when: sql)_

## Rules — Testing

See [`references/testing.md`](./references/testing.md).

- **GO-017** — Table-driven tests with subtests; `t.Helper()` in test helpers; `t.Parallel()` only for truly independent cases.
- **GO-018** — Gate CI on `go test -race` over all packages; the race detector is the only tool that finds data races, and a green run is evidence, not proof.
- **GO-023** — Test every custom `slog.Handler` with `testing/slogtest.Run`; the built-in handlers need nothing. _(when: slog)_
- **GO-024** — Pass `t.Context()` to whatever a test starts that takes a context; it is canceled just before `t.Cleanup` runs. _(requires go>=1.24)_
- **GO-025** — Fuzz parsers of untrusted input with `f.Fuzz`; run bounded `go test -fuzz` per target in CI and commit `testdata/fuzz/` findings.
- **GO-028** — Use `testing/synctest` (`synctest.Test` + `synctest.Wait`) for deterministic time and concurrency tests. _(requires go>=1.25)_
- **GO-037** — Isolate test state with `t.TempDir()`, `t.Setenv()`, and `t.Chdir()`. _(requires go>=1.24)_

## Rules — Tooling, modules & logging

See [`references/tooling.md`](./references/tooling.md).

- **GO-015** — Commit `go.mod` and `go.sum`; make all changes via `go` commands, run `go mod tidy` and `go mod verify`, and control `GOTOOLCHAIN` in CI.
- **GO-016** — Enforce `gofmt` + `go vet` over all packages in pre-commit and CI; add `staticcheck` or `golangci-lint` v2 and run `go fix` for modernization.
- **GO-019** — Scan dependencies and stdlib for known vulnerabilities in CI with pinned `govulncheck`; call-graph reachability keeps the findings actionable. _(when: ci)_
- **GO-029** — Track dev/build tools with `go.mod` `tool` directives (`go get -tool` / `go tool`) instead of `tools.go` or `@latest`; isolate tools in `tools.mod` for libraries. _(requires go>=1.24)_
- **GO-030** — Standardize service logging on `log/slog` (`*Context` methods, typed `slog.Attr`, JSON handler in prod); never `log.Printf` or `fmt.Println` in services. _(when: binary)_
