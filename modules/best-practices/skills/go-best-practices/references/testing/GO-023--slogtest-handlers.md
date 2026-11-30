---
type: Best-Practice Rule
title: Test every custom `slog.Handler` with `testing/slogtest`
description: Test every custom `slog.Handler` with `testing/slogtest.Run`; the built-in handlers need nothing.
tags: [testing, logging]
x-bp-when: slog
---

**What.** A hand-written `log/slog` `Handler` (redaction, context
attributes, a custom output format — see GO-030) gets a test that calls
`slogtest.Run`. It runs the handler through the same cases as
`slogtest.TestHandler`, one subtest per case, and fails the cases where
the handler breaks the `slog.Handler` contract.

**Why.** The contract covers more than `Handle`: attributes, groups,
`WithAttrs`, `WithGroup`, and the standard keys all have rules. A handler
that gets one wrong still compiles and still writes logs, only wrong
ones. For example, a wrapper whose `WithGroup` returned itself prints normal
JSON yet fails `slogtest` with `unexpected key "a": a Handler should handle
the WithGroup method` and `missing group "G"`.

**How.**

```go
func TestRedactingHandler(t *testing.T) {
	var buf bytes.Buffer
	slogtest.Run(t,
		func(t *testing.T) slog.Handler {
			buf.Reset()
			return NewRedactingHandler(slog.NewJSONHandler(&buf, nil))
		},
		func(t *testing.T) map[string]any { // one record per case
			m := map[string]any{}
			if err := json.Unmarshal(buf.Bytes(), &m); err != nil {
				t.Fatal(err)
			}
			return m
		})
}
```

**When NOT to apply.** Code that only uses the built-in `TextHandler` or
`JSONHandler` has nothing to test. A handler that drops a checked
attribute on purpose (a redactor) must add it back in the result function,
as the docs require: "the results function should check for its absence
and add it to the map it returns". Output that is not JSON needs a parser
in the result function, which is the cost of the test.
