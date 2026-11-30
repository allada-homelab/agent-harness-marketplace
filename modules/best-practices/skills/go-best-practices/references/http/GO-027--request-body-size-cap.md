---
type: Best-Practice Rule
title: Cap request bodies with `http.MaxBytesReader` and answer 413 on `*http.MaxBytesError`
description: Cap request bodies with `http.MaxBytesReader` before reading them; map `*http.MaxBytesError` to 413 and reject trailing JSON garbage.
tags: [input-validation, resource-limits]
x-bp-when: http-server
---

**What.** In every handler that reads a request body (`json.NewDecoder(r.Body)`,
`io.ReadAll`, form parsing), wrap `r.Body` first:
`r.Body = http.MaxBytesReader(w, r.Body, limit)`. When the read fails,
test `errors.AsType[*http.MaxBytesError](err)` (GO-005; or `errors.As` on Go
< 1.26) and reply `413 Request Entity Too Large`, not `400` or `500`. For JSON
APIs, reject unknown fields when appropriate (`dec.DisallowUnknownFields()`)
and reject trailing garbage after the first JSON value.

**Why.** `http.Server` limits header size (`MaxHeaderBytes`), not body
size, and GO-010's timeouts bound how long a client takes, not how much it
sends. A client on a fast link fits a 64 MiB body inside any sane
`ReadTimeout`; concurrent requests multiply the memory until the process is
OOM-killed. Wrapping `r.Body` with `http.MaxBytesReader` bounds memory per
request and signals the server to close the connection after replying `413`.
Meanwhile, `json.NewDecoder.Decode` stops after the first JSON value and
silently ignores trailing bytes (`{"id":1}{"id":2}`), which can cause
request-smuggling or validation mismatches with proxies.

Source: <https://pkg.go.dev/net/http#MaxBytesReader>

**How.**

```go
func createItem(w http.ResponseWriter, r *http.Request) {
	r.Body = http.MaxBytesReader(w, r.Body, 1<<20) // 1 MiB
	dec := json.NewDecoder(r.Body)
	dec.DisallowUnknownFields()

	var in Item
	if err := dec.Decode(&in); err != nil {
		if _, ok := errors.AsType[*http.MaxBytesError](err); ok {
			http.Error(w, "request body too large", http.StatusRequestEntityTooLarge)
			return
		}
		http.Error(w, "bad request", http.StatusBadRequest)
		return
	}
	if err := dec.Decode(&struct{}{}); !errors.Is(err, io.EOF) {
		http.Error(w, "request body must contain a single JSON object", http.StatusBadRequest)
		return
	}
	// ...
}
```

Set the limit per route from what the route legitimately accepts; apply it in a
middleware if every route shares one default limit.

**When NOT to apply.** Upload routes that stream the body to disk or object
storage in chunks need their own, larger limit (or a streaming quota) instead
of the JSON API default. Omit `DisallowUnknownFields()` on public APIs that
must stay forward-compatible with newer clients sending additional fields. A
reverse proxy that enforces body limits on every path already covers the edge,
but keeping the in-process limit protects the service if it is ever reached
directly.
