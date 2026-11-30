---
type: Best-Practice Rule
title: Prefer `COPY` over `ADD`; flag un-checksummed `ADD <url>` and local tar auto-extract
description: Prefer `COPY` over `ADD`; flag only un-checksummed `ADD <url>` (silent supply chain) and implicit local tar auto-extract. `ADD --checksum=` is the recommended remote fetch; pin a remote Git build context with `?tag=…&checksum=<sha>`, and authenticate downloads with `HTTP_AUTH_TOKEN_<host>` secrets, never a token in the URL.
tags: [supply-chain, input-validation]
x-bp-when: dockerfile
---

**What.** Use `COPY` for local files. Flag exactly two `ADD` patterns:
`ADD <url>` **without** `--checksum=`, and `ADD` of a local tar archive
that relies on implicit auto-extraction. `ADD --checksum=... <url>` is
the recommended way to fetch a remote artifact, not a violation.

`ADD` has two side effects `COPY` doesn't:

1. **Auto-extract local tar archives.** `ADD foo.tar.gz /app/` extracts the tarball — surprising, and almost never what the reader of the Dockerfile expects.
2. **Fetch remote URLs.** `ADD https://example.com/file.tar.gz /tmp/` downloads the URL during build — without `--checksum=` nothing verifies what came back.

**Why.** Both behaviors cause real bugs:

- **Tar auto-extraction is invisible.** Someone reading the Dockerfile sees `ADD foo.tar.gz /app/` and assumes a single file lands at `/app/foo.tar.gz`. Instead the tarball's contents explode into `/app/`, potentially overwriting files. The behavior depends on the file extension (`.tar`, `.tar.gz`, `.tgz`, `.tar.bz2`, `.tar.xz` are all auto-extracted; `.zip` is not).
- **Remote `ADD` without `--checksum` skips verification.** `ADD https://example.com/installer.sh /tmp/` produces no checksum check, no signature validation, and gives the network endpoint silent write access into your image at build time. If `example.com` is ever compromised or the URL ever serves a different file, the build silently picks up the change.

**How.** Replace the patterns:

```dockerfile
# bad — auto-extracts, surprising
ADD release.tar.gz /opt/

# good — explicit extract with visible options
COPY release.tar.gz /tmp/
RUN tar -xzf /tmp/release.tar.gz -C /opt/ \
 && rm /tmp/release.tar.gz
```

```dockerfile
# bad — no checksum, silent supply chain
ADD https://example.com/tool-v1.2.tar.gz /tmp/tool.tar.gz

# good — the build fails if the download doesn't match (Dockerfile >= 1.6)
ADD --checksum=sha256:<sha256-of-the-file> \
    https://example.com/tool-v1.2.tar.gz /tmp/tool.tar.gz

# good — extract a remote archive explicitly (Dockerfile >= 1.17)
ADD --checksum=sha256:<sha256-of-the-file> --unpack=true \
    https://example.com/tool-v1.2.tar.gz /opt/tool/
```

A Git source takes the commit SHA as its checksum:
`ADD --checksum=<full-commit-sha> https://github.com/org/repo.git#v1.2.3 /src`.

A remote Git **build context** has the same gap: `docker buildx build
'https://github.com/org/repo.git?tag=v1.2.3'` builds whatever the tag
points at now. Add `&checksum=<commit-sha>` (alias `commit`) so the
build fails when the ref resolves to another commit. Checked live:
`'https://github.com/moby/buildkit.git?tag=v0.21.1&checksum=deadbeef'`
failed with `expected checksum to match deadbeef, got 66735c67…`
(rc=1). A builder that can't parse Git URL queries needs
`BUILDX_SEND_GIT_QUERY_AS_INPUT=1`, which changes how the context
appears in provenance.

**Authenticated downloads.** Don't put a token in the `ADD` URL or in a
build arg: the URL sits in the Dockerfile, and build args are recorded
in history and provenance (SEC-006). Pass an `HTTP_AUTH_TOKEN_<host>`
secret, sent as `Authorization: Bearer <token>`, or an
`HTTP_AUTH_HEADER_<host>` secret, sent as the whole header value:

```bash
docker buildx build \
  --secret id=HTTP_AUTH_TOKEN_artifacts.example.com,env=ARTIFACT_TOKEN .
```

Checked live: `ADD http://127.0.0.1:18091/f /f` built with
`--secret id=HTTP_AUTH_TOKEN_127.0.0.1,env=TOK` reached the server with
`Authorization: Bearer abc`. The Dockerfile reference still says `ADD`
"doesn't support authentication" in the paragraph just above the one
that documents these secrets; the secrets work. `RUN curl` with a
secret mount (SEC-006) is the alternative.

Cite: [best practices — ADD or COPY](https://docs.docker.com/build/building/best-practices/#add-or-copy),
[Dockerfile reference — ADD](https://docs.docker.com/reference/dockerfile/#add),
[build context — URL queries](https://docs.docker.com/build/concepts/context/#url-queries),
[build secrets — HTTP authentication for COPY and ADD](https://docs.docker.com/build/building/secrets/#http-authentication-for-copy-and-add).

**When NOT to apply.**

- `ADD --checksum=... <url>` — this is the recommended form, not a finding.
- `ADD --keep-git-dir=true <git-url>` in a build stage whose `.git` never reaches the final image (SEC-013).
- An explicit `ADD --unpack=true` on a local archive — the extraction is visible, which is the whole point of the rule.
