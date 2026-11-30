---
type: Best-Practice Rule
title: Isolate test state with `t.TempDir()`, `t.Setenv()`, and `t.Chdir()`
description: Isolate test state with `t.TempDir()`, `t.Setenv()`, and `t.Chdir()`.
tags: [testing, environment-variables, filesystem]
x-bp-requires: go>=1.24
---

**What.** Use the standard `testing.T` isolation helpers instead of mutating
process-global state by hand: `t.TempDir()` for scratch files, `t.Setenv()`
for environment variables, and `t.Chdir()` (Go 1.24+) for working-directory
changes. Never hardcode temp paths, call raw `os.Setenv` / `os.Chdir` in tests,
or write manual `defer` restore blocks.

**Why.** Manual `os.Setenv` / `os.Chdir` leaks state across tests whenever a
test panics, calls `t.Fatal` before restoring, or runs alongside `t.Parallel()`.
Hardcoded temp directories collide between concurrent `go test` runs and leave
stale files behind. The `t.*` helpers register automatic restoration via
`t.Cleanup`, clean up temp directories even on failure, and — critically —
`t.Setenv` and `t.Chdir` *fail loudly* if called in a `t.Parallel()` test
instead of introducing a silent process-wide data race.

**How.**

```go
func TestLoadConfig(t *testing.T) {
	dir := t.TempDir()
	t.Chdir(dir)
	t.Setenv("APP_ENV", "test")

	if err := os.WriteFile("config.yaml", []byte("port: 8080\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	cfg, err := LoadConfig("config.yaml")
	if err != nil {
		t.Fatalf("LoadConfig: %v", err)
	}
	if cfg.Port != 8080 {
		t.Fatalf("Port = %d, want 8080", cfg.Port)
	}
}
```

**When NOT to apply.** When a test needs `t.Parallel()`, avoid mutating
process-global env vars or the working directory altogether — inject config
structs, `fs.FS`, or explicit directory paths (`t.TempDir()` works cleanly
with `t.Parallel()`). On Go < 1.24, `t.TempDir()` and `t.Setenv()` are
already available, while `t.Chdir()` requires Go 1.24+.
