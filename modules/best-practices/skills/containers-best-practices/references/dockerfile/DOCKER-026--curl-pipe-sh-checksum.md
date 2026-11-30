---
type: Best-Practice Rule
title: "`curl ... | sh` without checksum verification"
description: Never `curl ... | sh` without checksum verification — fetch remote artifacts with `ADD --checksum=sha256:...` (Dockerfile ≥1.6) or verify `sha256sum` before executing.
tags: [supply-chain, input-validation]
x-bp-when: dockerfile
---

**What.** Pattern: `RUN curl -fsSL https://example.com/install.sh | sh`
(or `wget | bash`, `curl | python`). Downloads a script from a remote
URL and pipes it directly to a shell. This is the supply-chain
equivalent of `eval`.

Adding `set -o pipefail` (DOCKER-015) makes the *failure mode* better
(a network error fails the build instead of being silently ignored),
but does nothing about the *substance* — you're still executing
whatever bytes happened to come back from the URL.

**Why.** The integrity guarantees of TLS only cover transport: bytes
arrive unmodified from whoever currently controls that hostname's
certificate. They do **not** cover:

1. **Hostname compromise.** If the upstream is compromised (domain takeover, account hijack on the install-script host), every build silently picks up the malicious payload starting at the next build. There's no version pin, no diff, no review surface.
2. **Silent script changes.** Upstream updates the script — fixes a bug, changes default behavior, adds telemetry, switches to a new package mirror. Your build's behavior changes overnight with no Dockerfile diff.
3. **No audit trail.** `docker history` shows `RUN curl ... | sh` but not what that script actually did. SBOMs are useless because the installer's installed *something* with no metadata.

Real-world examples of this going wrong: the [event-stream npm hack](https://github.com/dominictarr/event-stream/issues/116)
inserted malicious code via a transitive dependency — and any Dockerfile
that ran `npm install` against the registry picked it up. The script-pipe
pattern is the same risk, just one layer up.

**How.** What to flag:

```dockerfile
# all of these are red flags
RUN curl -fsSL https://example.com/install.sh | sh
RUN wget -qO- https://example.com/install.sh | bash
RUN curl -fsSL https://example.com/setup.py | python -
```

What to do instead — pin a specific release artifact, verify a
checksum, then execute:

```dockerfile
# good — fetch, verify, execute
RUN set -eux \
 && curl -fsSL -o /tmp/install.sh \
      https://github.com/example/tool/releases/download/v1.2.3/install.sh \
 && echo "abc123def456...  /tmp/install.sh" | sha256sum -c - \
 && bash /tmp/install.sh \
 && rm /tmp/install.sh
```

For a single remote file, `ADD --checksum` (Dockerfile syntax ≥1.6) does
the fetch-and-verify in one instruction and is what Docker's
[best practices](https://docs.docker.com/build/building/best-practices/#add-or-copy)
now recommend for remote artifacts — the build fails if the digest
doesn't match:

```dockerfile
# syntax=docker/dockerfile:1
ADD --checksum=sha256:<sha256-of-the-file> \
    https://github.com/example/tool/releases/download/v1.2.3/tool-linux-amd64.tar.gz /tmp/tool.tar.gz
```

A Git source takes the commit SHA as its checksum
(`ADD --checksum=<commit-sha> https://github.com/org/repo.git#v1.2.3 /src`),
and `ADD --unpack=true` (syntax ≥1.17) extracts a remote archive
explicitly. See SEC-017.

Even better — fetch the *binary* directly and skip the install script:

```dockerfile
# best — install script is just a download+chmod helper anyway
ARG TOOL_VERSION=1.2.3
ARG TOOL_SHA256=abc123def456...
RUN curl -fsSL -o /usr/local/bin/tool \
      "https://github.com/example/tool/releases/download/v${TOOL_VERSION}/tool-linux-amd64" \
 && echo "${TOOL_SHA256}  /usr/local/bin/tool" | sha256sum -c - \
 && chmod +x /usr/local/bin/tool
```

For tools published as OCI images, the cleanest pattern is
`COPY --from=`:

```dockerfile
COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /usr/local/bin/uv
```

That's auditable, pinned, and bypasses the install-script question
entirely. Where the publisher attests its images, verify the pin once
(`gh attestation verify --owner astral-sh oci://ghcr.io/astral-sh/uv:0.13.7`).
UV-001 shows the pattern in detail.

Cite: [Dockerfile reference — ADD --checksum](https://docs.docker.com/reference/dockerfile/#add---checksum).

**When NOT to apply.** Genuinely interactive *human* use (a dev
container `postCreateCommand` running an installer for an end-user
tool) is lower-stakes — but even there, prefer the pinned-checksum
path because dev containers are rebuilt frequently. The rule applies
hardest to production / shared images.
