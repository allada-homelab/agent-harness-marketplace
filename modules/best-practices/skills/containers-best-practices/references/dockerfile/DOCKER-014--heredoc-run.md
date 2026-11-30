---
type: Best-Practice Rule
title: Use HereDoc syntax for multi-line `RUN` statements
description: Use HereDoc syntax (`RUN <<EOF ... EOF`) for multi-line `RUN` blocks.
tags: [formatting]
x-bp-when: dockerfile
---

**What.** Prefer BuildKit's heredoc form for multi-line commands instead of
backslash-continued `&&` chains.

**Why.** Heredocs are more readable, easier to diff, harder to break with
a stray trailing space after `\`, and copy/pasteable into a shell for
debugging. They're also forgiving about command boundaries — adding or
removing a line doesn't require fixing trailing `&&` and `\` on neighbors.

**How.**

```dockerfile
# syntax=docker/dockerfile:1
RUN <<EOF
set -eux
apt-get update
apt-get install -y --no-install-recommends curl ca-certificates
rm -rf /var/lib/apt/lists/*
EOF
```

```dockerfile
# good — exec form with a specific shell + pipefail
RUN <<-"BASH" /bin/bash -eo pipefail
  curl -fsSL https://example.com/tool.tar.gz | tar -xz -C /opt
  /opt/tool/install.sh
BASH
```

Heredocs work with any `RUN` step that BuildKit handles. The `set -eux`
prefix (or `set -eo pipefail`) makes errors visible — without it, the
default `sh -c` keeps going after a failing step.

**When NOT to apply.** Single-command `RUN` lines (the heredoc adds noise).
Pre-BuildKit builders (the legacy builder doesn't parse this syntax) —
though everything modern uses BuildKit (SEC-002).
