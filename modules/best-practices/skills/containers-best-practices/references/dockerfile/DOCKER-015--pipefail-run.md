---
type: Best-Practice Rule
title: Use `set -o pipefail` for piped commands inside `RUN`
description: Use `set -o pipefail` (or exec-form bash) for piped `RUN` commands.
tags: [error-handling]
x-bp-when: dockerfile
---

**What.** When a `RUN` step contains a pipe (`|`), prefix it with
`set -o pipefail` (or use bash explicitly) so the step fails if *any*
command in the pipeline fails — not just the last one.

**Why.** Docker runs `RUN` steps through `/bin/sh -c` by default, which
only checks the exit status of the *last* command in a pipeline. Real
failure mode: `RUN curl -fsSL https://example.com/installer.sh | sh` —
if `curl` fails (network down, URL moved, 404), `sh` still happily reads
an empty pipe and exits 0. Your build "succeeds" with nothing installed.

**How.**

```dockerfile
# good — pipefail catches curl failures
RUN set -o pipefail && curl -fsSL https://example.com/installer.sh | sh
```

For images whose default shell is `dash` (Debian/Ubuntu — `/bin/sh` is
dash, not bash, and dash doesn't support `pipefail`), use the exec form
to run bash explicitly:

```dockerfile
RUN ["/bin/bash", "-c", "set -o pipefail && curl -fsSL https://example.com/installer.sh | sh"]
```

Or change the default shell once for the whole Dockerfile:

```dockerfile
SHELL ["/bin/bash", "-eo", "pipefail", "-c"]
# pipefail now applies
RUN curl -fsSL https://example.com/installer.sh | sh
```

Reference: [Docker — Using pipes in RUN](https://docs.docker.com/build/building/best-practices/#using-pipes).

**When NOT to apply.** `RUN` steps with no pipes — pipefail is irrelevant
there. Throwaway local images where silent failures are OK (rare; the
debugging cost almost always outweighs the noise of an extra flag).
