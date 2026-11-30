---
type: Best-Practice Rule
title: Table-driven tests with subtests; `t.Helper()` in helpers; `t.Parallel()` only for independent cases
description: Table-driven tests with subtests; `t.Helper()` in test helpers; `t.Parallel()` only for truly independent cases.
tags: [testing]
---

**What.** Structure tests as a table of `{name, input, want}` cases executed
under `t.Run(name, ...)` subtests. When a helper reports a test failure, mark
it `t.Helper()` so the failure points at the calling test line, not the helper
internals. Call `t.Parallel()` only where subtests share no state.

**Why.** A flat list of `if got != want` blocks can't tell you *which* case
failed, and debugging requires reading the whole function; subtests name each
case and let `go test -run 'TestParse/short'` target one. `t.Helper()` moves
failure attribution from helper internals (which are the same for every case)
to the line that called them. `t.Parallel()` speeds up independent cases but
breaks anything touching shared state — the same temp file, a shared DB, the
clock — and with `t.Run` it *reorders* execution, so cases must be genuinely
isolated before you add it.

**How.**

```go
func TestParse(t *testing.T) {
	tests := []struct {
		name, in, want string
	}{
		{"empty", "", ""},
		{"quoted", `"hi"`, "hi"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			got := Parse(tt.in)
			if got != tt.want {
				t.Fatalf("Parse(%q) = %q, want %q", tt.in, got, tt.want)
			}
		})
	}
}

func compare(t *testing.T, got, want string) {
	t.Helper() // failure shows the caller's line
	if got != want {
		t.Errorf("got %q, want %q", got, want)
	}
}
```

**When NOT to apply.** A single assertion or a quick reproduction doesn't need
the ceremony — but more than ~2 cases earns the table. Integration tests
sharing a real database, ports, or files should generally *not* run
`t.Parallel()` (they serialize on the shared resource). Unit tests with no
shared state should. Don't add `t.Parallel()` "for speed" to cases that read a
shared package-level variable — that's a data race, not a speedup.
