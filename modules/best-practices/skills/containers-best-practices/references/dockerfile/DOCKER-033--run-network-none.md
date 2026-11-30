---
type: Best-Practice Rule
title: Pin `RUN --network=none` on steps that must not touch the network
description: Pin `RUN --network=none` on steps that must not touch the network, to enforce reproducibility.
tags: [network, reproducibility, supply-chain]
x-bp-when: dockerfile
---

**What.** Add `--network=none` to a `RUN` step that should run with no
network access, so any accidental fetch fails loudly instead of silently
pulling from the internet.

**Why.** A build that *claims* to be reproducible (DOCKER-030) or to
install only from already-present, pinned artifacts can be quietly
undermined by a stray `pip install`, `curl`, or `go get` inside a step.
`--network=none` makes the "this step is offline" intent enforceable —
the step fails if it reaches for the network, surfacing the hidden
dependency instead of baking a non-reproducible, unpinned pull.

**How.**

```dockerfile
# deps already vendored/copied; compiling must not fetch anything
RUN --network=none python -m compileall -q /app
```

**When NOT to apply.** Steps that legitimately need the network (the
actual `apt-get`/`uv sync`/`npm ci`). Use it on the *post-fetch* steps
(compile, test, assemble), not the fetch itself.
