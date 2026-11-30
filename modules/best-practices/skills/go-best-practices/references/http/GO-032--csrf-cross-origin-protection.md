---
type: Best-Practice Rule
title: Defend cookie-authenticated endpoints against CSRF with `http.CrossOriginProtection`
description: Defend cookie-authenticated endpoints against CSRF with `http.CrossOriginProtection`.
tags: [auth, input-validation]
x-bp-when: http-server
x-bp-requires: go>=1.25
---

**What.** Wrap cookie-authenticated `http.Handler` trees with
`http.NewCrossOriginProtection()` so the standard library rejects unsafe
cross-origin browser requests (`POST`, `PUT`, `PATCH`, `DELETE`) using the
browser's `Sec-Fetch-Site` and `Origin` headers — with no synchronizer tokens
or session-store state required.

**Why.** Classic HTML forms and `fetch` calls from attacker-controlled sites
automatically attach your users' cookies on cross-origin state-changing
requests. Hand-rolled CSRF token middlewares are easy to misconfigure (missing
routes, token leaks, SameSite edge cases, or broken multi-tab UX), and relying
solely on `SameSite=Lax` still leaves same-site subdomain attacks and older
edge cases exposed. Go 1.25's `http.CrossOriginProtection` implements the
modern Fetch-Metadata defense: safe methods (`GET`, `HEAD`, `OPTIONS`) and
same-origin requests pass, while cross-origin unsafe requests are rejected
with `403 Forbidden` unless explicitly allow-listed.

**How.**

```go
csrf := http.NewCrossOriginProtection()
if err := csrf.AddTrustedOrigin("https://app.example.com"); err != nil {
	return fmt.Errorf("configure trusted origin: %w", err)
}
// Exempt machine-to-machine webhook endpoints that authenticate via HMAC signature:
csrf.AddInsecureBypassPattern("/webhooks/")

srv := &http.Server{
	Addr:              ":8080",
	Handler:           csrf.Handler(mux),
	ReadHeaderTimeout: 5 * time.Second,
}
```

**When NOT to apply.** Pure token-authenticated APIs that never accept ambient
browser credentials (cookies, HTTP Basic auth, client TLS certs) and require an
explicit `Authorization: Bearer` header on every request are not vulnerable to
cookie CSRF. Remember that `CrossOriginProtection` is a CSRF defense, not a
CORS policy — if a separate browser origin legitimately calls your API, you
still need explicit CORS headers alongside `AddTrustedOrigin`.
