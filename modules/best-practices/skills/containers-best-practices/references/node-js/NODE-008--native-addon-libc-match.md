---
type: Best-Practice Rule
title: Match builder/runtime libc and OpenSSL for native addons and Prisma
description: Match builder and runtime OS/libc/OpenSSL major (`-trixie-slim` ↔ `-trixie-slim`) for native Node addons (`sharp`, `better-sqlite3`) and Prisma ≤6 (`binaryTargets = ["native", "debian-openssl-3.0.x"]` + runtime `openssl`; Prisma 7's default client has no native query engine).
tags: [compatibility, dependencies]
x-bp-when: node-js
---

**What.** Keep `builder` and `final` stages on the same Node major and OS/libc
family (e.g., `node:24-trixie` builder → `node:24-trixie-slim` runtime) when
using native `.node` addons (`sharp`, `better-sqlite3`, `bcrypt`) or Prisma
with its Rust query engine (Prisma ≤6). For Prisma ≤6 on Debian Bookworm/Trixie,
declare `binaryTargets = ["native", "debian-openssl-3.0.x"]` in `schema.prisma`
and ensure `openssl` is installed in the slim runtime stage. *(Prisma 7's
default JS/WASM client removes the native query-engine binary, making
`binaryTargets` unnecessary there.)*

**Why.** Native addons compile against a specific Node ABI and C library
(`glibc` vs `musl`), and Prisma query engines dynamically link the exact
OpenSSL major (`1.1.x` vs `3.0.x`). Copying `node_modules` from a Debian
builder into an Alpine runtime (or omitting `openssl` in a slim runner) causes
immediate runtime crashes (`Prisma Client could not locate the Query Engine` or
`Error loading shared library`).

**How.**

```prisma
// prisma/schema.prisma
generator client {
  provider      = "prisma-client-js"
  binaryTargets = ["native", "debian-openssl-3.0.x"]
}
```

In the `builder` stage, use `node:24-trixie` (full Debian image, which already
ships Python/make/g++ for compiling `better-sqlite3` — DOCKER-044) or install
build tools via `apt-get`, run `npx prisma generate`, and copy only the
production `node_modules` and generated Prisma client into `node:24-trixie-slim`
with `openssl` installed.

**When NOT to apply.** Pure-JavaScript apps with no native `.node` bindings or
ORM query engines.
