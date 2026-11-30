---
type: Best-Practice Rule
title: Use `crypto/rand` for secrets, tokens, and password material; `math/rand/v2` is not a security RNG
description: Use `crypto/rand` for secrets, tokens, and password material; `math/rand/v2` is not a security RNG.
tags: [secrets]
---

**What.** Security-sensitive randomness — API keys, session tokens, password
salts, password-reset codes, unguessable IDs — comes from `crypto/rand`
(`crypto/rand.Text` on Go 1.24+, `crypto/rand.Read`, or
`crypto/rand.Int(rand.Reader, max)`). `math/rand/v2` (and legacy `math/rand`)
is a deterministic PRNG for simulation and tests; anything an attacker can
observe or predict must not come from it.

**Why.** Non-cryptographic PRNG state is recoverable from its output, so its
values are predictable to someone observing a few outputs. Auto-seeding does not
change that: the `math/rand/v2` docs explicitly warn that "This package's
outputs might be easily predictable regardless of how it's seeded"
([math/rand/v2](https://pkg.go.dev/math/rand/v2)). A token an attacker can
predict defeats auth, reset, and CSRF protection — the class of bug behind
real account-takeover incidents. `crypto/rand` draws from the OS CSPRNG and
produces values that are not feasibly distinguishable from uniform randomness.

**How.**

```go
import (
	"crypto/rand"
	"encoding/base64"
)

// Go 1.24+: ≥128 bits of entropy, base32 — ideal for tokens and reset codes
token := rand.Text()

// Arbitrary byte length (all Go versions; crashes on OS RNG failure since Go 1.24)
b := make([]byte, 32)
_, _ = rand.Read(b)
key := base64.RawURLEncoding.EncodeToString(b) // URL-safe, no padding
```

Prefer `crypto/rand.Int` when you need a bounded integer without modulo bias.

**When NOT to apply.** Simulations, games, backoff jitter, tests, and
benchmarking want fast or reproducible randomness — use `math/rand/v2` there
(with a seeded `rand.New(rand.NewPCG(s1, s2))` for deterministic tests). The
moment a value becomes a security boundary — login tokens, password-reset
links, CSRF tokens, unguessable IDs, encryption keys — it must come from
`crypto/rand`.
