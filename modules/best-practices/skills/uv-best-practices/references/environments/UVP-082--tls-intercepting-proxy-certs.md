---
type: Best-Practice Rule
title: Behind a TLS-intercepting proxy, trust the corporate CA with `system-certs`; never commit `allow-insecure-host`
description: Behind a TLS-intercepting proxy, trust the corporate CA with `system-certs` (or a complete PEM bundle in `SSL_CERT_FILE`/`SSL_CERT_DIR`); never commit `allow-insecure-host`.
tags: [tls, network, supply-chain]
x-bp-when: env-overrides
x-bp-requires: uv>=0.11.0
---

**What.** When a corporate proxy re-signs HTTPS traffic, make uv trust
the corporate root through the operating system's certificate store:
`system-certs = true` in `uv.toml`, `UV_SYSTEM_CERTS=true`, or
`--system-certs`. If you must point uv at a bundle instead, give
`SSL_CERT_FILE` / `SSL_CERT_DIR` a *complete* PEM bundle (public roots
plus the corporate CA). Do not add `allow-insecure-host` to
`pyproject.toml`, `uv.toml` or CI.

**Why.** `allow-insecure-host` turns verification off for those hosts;
the settings schema warns it "bypasses SSL verification and could
expose you to MITM attacks". `SSL_CERT_FILE` / `SSL_CERT_DIR` fail the
other way: when set, they "**override** the default certificate source
entirely — only the provided certificates will be trusted. If a
configured file or directory does not exist or contains no valid
certificates, no default certificates will be trusted", and DER-encoded
files are not supported
([certificates docs](https://docs.astral.sh/uv/concepts/authentication/certificates/#custom-certificates)).
In uv 0.13.7, `SSL_CERT_FILE` pointing at a missing file made a
`uv pip install` against pypi.org fail with `invalid peer certificate:
UnknownIssuer`. A bundle holding only the corporate CA breaks every
host the proxy does not intercept in the same way.

**How.**

```toml
# uv.toml (or ~/.config/uv/uv.toml on a managed workstation)
system-certs = true
```

```bash
# CI runner or container image whose OS store already holds the corporate CA
export UV_SYSTEM_CERTS=true
```

Below uv 0.11.0 the same switch is spelled `--native-tls` /
`UV_NATIVE_TLS` (deprecated in 0.11.0 with identical behaviour).

**When NOT to apply.** Machines without an intercepting proxy: uv's
bundled Mozilla roots are the default and need no setting. A
throwaway local index on `localhost` with a self-signed certificate may
use `allow-insecure-host` on the command line, never in committed
config.
