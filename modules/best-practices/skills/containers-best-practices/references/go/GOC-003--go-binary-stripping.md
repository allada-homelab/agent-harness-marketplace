---
type: Best-Practice Rule
title: Strip static Go binaries with `-trimpath -ldflags="-s -w"`
description: Strip static Go binaries with `-trimpath -ldflags="-s -w"` for smaller, reproducible images.
tags: [image-size, reproducibility]
x-bp-when: go
---

**What.** Pass `-trimpath` and `-ldflags="-s -w"` to `go build` for production
container images.

**Why.** By default, `go build` embeds absolute build-directory paths (hurting
build reproducibility and leaking layout) plus DWARF debug tables (`-w`) and
the ELF symbol table (`-s`). Stripping them cuts binary size by 20–35% with
zero impact on Go's runtime stack traces (Go panics use its own embedded
`pclntab`, not DWARF).

**How.**

```dockerfile
RUN CGO_ENABLED=0 GOOS=${TARGETOS:-linux} GOARCH=${TARGETARCH:-amd64} \
    go build -trimpath -ldflags="-s -w" -o /out/app ./cmd/app
```

For version metadata, inject build args via `-X` at the end of `-ldflags`
(`-ldflags="-s -w -X main.version=${VERSION}"`), keeping the `ARG VERSION`
immediately before `go build` so it does not bust `go mod download`.

**When NOT to apply.** Debug images meant to run under `delve` or continuous
profilers that require DWARF line info inside the binary itself (alternatively,
archive unstripped binaries out-of-band during CI).
