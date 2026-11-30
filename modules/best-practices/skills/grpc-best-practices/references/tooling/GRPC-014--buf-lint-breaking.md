---
type: Best-Practice Rule
title: Manage schemas with `buf`; gate CI on `buf lint` + `buf breaking --against`; keep generated code in sync
description: "Manage schemas with `buf` (`buf.yaml`, `buf.gen.yaml`, `buf.lock`); gate CI on `buf lint`, `buf breaking --against` (with `fetch-depth: 0`), and zero generation drift."
tags: [linting, ci, compatibility]
x-bp-when: proto
---

**What.** Author `.proto` files in a `buf` workspace (`buf.yaml` +
`buf.gen.yaml` + committed `buf.lock`), enforce `buf lint` (style +
correctness rules), check breaking changes against the default branch or last
release tag with `buf breaking --against`, and generate code deterministically
with `buf generate`. In CI, check out with `fetch-depth: 0` (or fetch the base
ref) so `--against .git#...` works, and fail if generated code has drifted.

**Why.** Schema drift and accidental breaking changes are the #1 compatibility
incident: field numbers reused ([GRPC-001](../proto-design/GRPC-001--field-number-permanence.md)), enums
renumbered ([GRPC-019](../proto-design/GRPC-019--enum-unspecified-zero.md)), types changed — all caught
mechanically by `buf breaking` when CI has git history, and silently shipped
when shallow clones (`fetch-depth: 1`) break or skip the check. Uncommitted
`buf.lock` files let BSR dependencies (like `buf.build/bufbuild/protovalidate`)
float across builds, and hand-maintained per-service `protoc` Makefiles rot.

**How.**

```yaml
# buf.yaml
version: v2
modules:
  - path: proto
deps:
  - buf.build/bufbuild/protovalidate
lint:
  use: [STANDARD]
breaking:
  use: [FILE]
```

```yaml
# buf.gen.yaml
version: v2
managed:
  enabled: true
plugins:
  - local: protoc-gen-go
    out: gen
    opt: paths=source_relative
  - local: protoc-gen-go-grpc
    out: gen
    opt: paths=source_relative
```

```bash
buf dep update                             # commits pinned digests into buf.lock
buf lint
buf breaking --against '.git#branch=main'  # requires git history (CI: fetch-depth: 0)
buf generate
git diff --exit-code gen/                  # fail CI if generated code drifted
```

**When NOT to apply.** Pre-GA `v1alpha1` schemas may relax `buf breaking`
between iterations (`buf lint` always pays). A working deterministic `protoc`
setup (e.g. Bazel `proto_library`) shouldn't churn for its own sake — the
load-bearing requirements are an enforced lint + breaking gate, pinned
dependencies, and zero-drift code generation.
