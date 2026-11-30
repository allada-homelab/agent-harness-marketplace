---
type: Best-Practice Rule
title: Fuzz parsers of untrusted input with `f.Fuzz`; commit the inputs the fuzzer finds
description: Fuzz parsers of untrusted input with `f.Fuzz`; run bounded `go test -fuzz` per target in CI and commit `testdata/fuzz/` findings.
tags: [testing, input-validation, ci]
---

**What.** A function that parses bytes or strings from outside the
process (a wire protocol, a file format, a query string) gets a fuzz
test. Seed it with `f.Add`, check a property in `f.Fuzz` (no panic, a
round trip, an invariant), and run `go test -fuzz` for a bounded time in
CI or on a schedule. Commit the files the fuzzer writes to
`testdata/fuzz/<FuzzName>/`.

**Why.** Table tests check the inputs someone thought of. The
coverage-guided fuzzer generates inputs that reach new code paths, and
that is where panics on malformed input hide (a crash on input is a DoS
for a server). When `-fuzz` finds a failing input, it minimizes it and writes
it to `testdata/fuzz/<FuzzName>/<hash>`; a plain `go test` then runs that
corpus entry as a permanent regression test, but only if the file is committed.

**How.**

```go
func FuzzParseKV(f *testing.F) {
	f.Add("a=1")
	f.Add("key=")
	f.Fuzz(func(t *testing.T, s string) {
		k, v, err := ParseKV(s)
		if err != nil {
			return // rejecting input is fine; panicking is not
		}
		if k2, v2, err := ParseKV(k + "=" + v); err != nil || k2 != k || v2 != v {
			t.Fatalf("round trip %q: got (%q, %q, %v), want (%q, %q)", s, k2, v2, err, k, v)
		}
	})
}
```

```bash
go test -run='^$' -fuzz='^FuzzParseKV$' -fuzztime=60s ./internal/kv
```

`-fuzz` takes one package ("cannot use -fuzz flag with multiple
packages") and must match exactly one fuzz test ("-fuzz matches more than
one fuzz test"), so CI runs one command per target.

**When NOT to apply.** Code that never sees untrusted or unstructured
input gains little. Fuzz arguments are limited to basic types (`string`,
`[]byte`, the integer and float types, `bool`), so build structured
values from them inside the target. Run fuzzing on amd64 or arm64; the
docs say coverage instrumentation is "currently AMD64 and ARM64". Without
`-fuzztime`, a run that finds nothing can go on indefinitely, so always
set it in CI.
