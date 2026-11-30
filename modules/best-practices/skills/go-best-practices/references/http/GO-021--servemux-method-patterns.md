---
type: Best-Practice Rule
title: Route with `http.ServeMux` method and wildcard patterns; read wildcards with `r.PathValue`
description: Route with `http.ServeMux` patterns (`"GET /items/{id}"`, `{path...}`, `{$}`) and `r.PathValue`; the module's `go` line must be 1.22+ or patterns silently 404.
tags: [compatibility, versioning]
x-bp-when: http-server
---

**What.** Register handlers on the standard `http.ServeMux` with the Go
1.22+ pattern syntax, `[METHOD ][HOST]/[PATH]`: `"GET /items/{id}"`,
`"GET /files/{path...}"` (the rest of the path), and `"GET /{$}"` (exactly
`/`). Read a wildcard with `r.PathValue("id")`. Don't hand-parse
`r.URL.Path`, and don't add a third-party router just to get methods and
path parameters. For cookie-authenticated state-changing routes, wrap the mux
in `http.CrossOriginProtection` (GO-032).

**Why.** Prefix routing with `strings.Split` and `if r.Method != ...` checks
in each handler gets method handling wrong (no `405 Method Not Allowed`, no
`Allow` header) and mis-parses paths. `http.ServeMux` handles this once: a
`POST` to a `GET`/`DELETE` route gets `405` with `Allow: DELETE, GET, HEAD`,
a `GET` pattern also matches `HEAD`, the most specific pattern wins, and two
conflicting patterns panic at registration instead of one shadowing the other
at runtime. The trap is the `go` line in `go.mod`, not the installed toolchain
version: in a module declaring `go 1.21`, `"GET /items/{id}"` compiles and
runs, yet `GET /items/5` silently returns `404` (only `go vet` / `go test`
report that `PathValue` requires `go1.22` or later).

**How.**

```go
mux := http.NewServeMux()
mux.HandleFunc("GET /items/{id}", getItem)
mux.HandleFunc("DELETE /items/{id}", deleteItem)
mux.HandleFunc("GET /files/{path...}", serveFile) // remainder, slashes included
mux.HandleFunc("GET /{$}", home)                  // exactly "/", not every path

func getItem(w http.ResponseWriter, r *http.Request) {
	id, err := strconv.ParseInt(r.PathValue("id"), 10, 64)
	if err != nil {
		http.Error(w, "bad id", http.StatusBadRequest)
		return
	}
	fmt.Fprintf(w, "item %d", id)
}
```

**When NOT to apply.** Patterns the mux cannot express still need a third-party
router or your own parsing: wildcards must be whole segments (`"/b_{bucket}"`
is invalid), and there are no regex constraints. Raise the module's `go` line
to `1.22` or later before relying on patterns, and ensure
`GODEBUG=httpmuxgo121=1` is not set, because it restores the old matching.
