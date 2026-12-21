---
type: Best-Practice Rule
title: Behind a TLS-intercepting proxy, select the system CA store explicitly with `tls-ca-store`; never use the removed `native-tls` or commit `allow-insecure-host`
description: Behind a TLS-intercepting proxy, set `tls-ca-store = "system"` (`system-certs` before uv 0.13.17) or a complete PEM bundle in `SSL_CERT_FILE`/`SSL_CERT_DIR`; never use the removed `native-tls` or commit `allow-insecure-host`.
tags: [tls, network, supply-chain]
x-bp-when: env-overrides
x-bp-requires: uv>=0.11.0
generated: {by: "process:rules-sweep", at: "2026-12-21T11:32:14.851455Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:32:14.851455Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
---

**What.** When a corporate proxy re-signs HTTPS traffic, make uv trust
the corporate root through the operating system's certificate store, and
select that store explicitly rather than relying on the platform
default: `tls-ca-store = "system"` in `uv.toml`, `UV_TLS_CA_STORE=system`
or `--tls-ca-store system` (uv 0.13.17 and newer). For uv 0.11.0 to
0.13.16 the spelling is `system-certs = true`, `UV_SYSTEM_CERTS=true` or
`--system-certs`. If you must point uv at a bundle instead, give
`SSL_CERT_FILE` / `SSL_CERT_DIR` a *complete* PEM bundle (public roots
plus the corporate CA). Do not add `allow-insecure-host` to
`pyproject.toml`, `uv.toml` or CI, and do not use `native-tls` /
`--native-tls` / `UV_NATIVE_TLS`: uv 0.14.0 removed them.

**Why.** The default store depends on the platform. Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/authentication/certificates.md

> On macOS and Windows, uv uses the system certificate store by default. On Linux, uv uses bundled Mozilla root certificates by default.

and "A future release will prefer the system store on Linux", so a Linux
runner behind an intercepting proxy trusts only the bundled roots until
you select `system`. Two caveats come with that choice:

1. On Linux, selecting only `system` does not fall back to the bundled
   roots when the OS store is missing. Install `ca-certificates` in
   minimal images, or select both stores (`tls-ca-store = ["system", "bundled"]`).
2. Do not include `bundled` where your organization removed a root from
   the system store: "including `bundled` can cause uv to trust it again".

`allow-insecure-host` turns verification off for those hosts; the
settings schema warns it "bypasses SSL verification and could expose you
to MITM attacks". `SSL_CERT_FILE` / `SSL_CERT_DIR` fail the other way
(Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/authentication/certificates.md):

> A non-empty value for either variable **overrides** the default certificate source. If a path is missing or contains no valid certificates, uv does not fall back to the default roots.

DER-encoded files are not supported, and custom certificates override the
selected stores. In uv 0.13.7, `SSL_CERT_FILE` pointing at a missing file
made a `uv pip install` against pypi.org fail with `invalid peer
certificate: UnknownIssuer`. A bundle holding only the corporate CA breaks
every host the proxy does not intercept in the same way.

The `native-tls` options were deprecated in uv 0.11.0 and removed in
0.14.0 (Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/CHANGELOG.md): "uv rejects `--native-tls` and
`--no-native-tls`, ignores `UV_NATIVE_TLS`, and no longer recognizes the
`native-tls` setting." Observed on uv 0.14.0: `uv pip install --native-tls`
exits with "unexpected argument '--native-tls' found"; `native-tls = true` in
`uv.toml` prints "Ignoring unknown setting `native-tls` in `uv.toml`" and
is ignored; `UV_NATIVE_TLS=1` is ignored with no output. A CI job that
still carries one of them silently loses proxy trust on Linux.

**How.**

```toml
# uv.toml (or ~/.config/uv/uv.toml on a managed workstation)
tls-ca-store = "system"
```

```bash
# CI runner or container image whose OS store already holds the corporate CA
export UV_TLS_CA_STORE=system
```

Observed on uv 0.14.0: `uv sync --help` lists `--tls-ca-store <STORE>`
with possible values `system, bundled` and env `UV_TLS_CA_STORE`, and
`tls-ca-store = "system"` in `uv.toml` and
`UV_TLS_CA_STORE=system,bundled` both resolve normally. For a repo that
must also run on uv 0.11.0 to 0.13.16, keep the older spelling
(`system-certs = true` / `UV_SYSTEM_CERTS=true`); uv 0.14.0 still accepts
it. To try the Linux system-store default early, pass
`--preview-features system-certs-default`.

**When NOT to apply.** Machines without an intercepting proxy: the
platform default already works and needs no setting (bundled Mozilla
roots on Linux; the system store on macOS and Windows since uv 0.14.0). A
throwaway local index on `localhost` with a self-signed certificate may
use `allow-insecure-host` on the command line, never in committed
config.
