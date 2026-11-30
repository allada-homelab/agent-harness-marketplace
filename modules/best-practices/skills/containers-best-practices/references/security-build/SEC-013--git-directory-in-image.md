---
type: Best-Practice Rule
title: Add `.git/` to `.dockerignore` (and never `COPY .git`)
description: "`.git/` must be in `.dockerignore` and never `COPY`'d (or `ADD --keep-git-dir=true`'d) into the final image — leaks full repo history, rotated secrets, internal codenames."
tags: [secrets, image-size]
x-bp-when: dockerfile
---

**What.** `.git/` must be excluded by `.dockerignore`, and no Dockerfile
instruction should explicitly `COPY .git` into a stage that ends up in
the final image. This is a *specific instance* of SEC-001 / SEC-015, but
flag it separately because the failure mode is uniquely severe.

**Why.** The `.git/` directory contains the **entire repository history**.
Three concrete failure modes:

1. **Rotated secrets are recoverable.** A secret committed once, then "removed" in a later commit (without `git filter-repo` / BFG history rewrite), still lives in the packfiles. Anyone with `docker pull` access can clone the embedded repo and recover it: `docker run --rm -v $(pwd)/out:/out image cp -r /app/.git /out && git -C out log -p`.
2. **Branch names + commit messages leak project intent.** Internal codenames, customer names in commit messages, references to private repos, security incident commits ("fix CVE-2024-X before disclosure") — all of it ships in the image.
3. **`.git/config` often contains tokens.** If anyone on the team has ever cloned with `https://x-access-token:$GITHUB_TOKEN@github.com/...` and that local clone became the build context, the token is now in the layer.

**How.** First line of `.dockerignore`:

```
.git
.gitignore
.gitattributes
.github
```

If the build genuinely needs the commit SHA for a version label, pass it
as a build arg, not via `.git`:

```dockerfile
ARG GIT_SHA
LABEL org.opencontainers.image.revision=$GIT_SHA
```

```bash
docker build --build-arg GIT_SHA=$(git rev-parse HEAD) .
```

If you need richer git metadata (tags, branch, dirty state) at build
time, compute it on the host into a file and `COPY` that single file —
not the whole `.git/` tree:

```bash
git describe --tags --dirty --always > build-info.txt
docker build .
```

```dockerfile
COPY build-info.txt /app/build-info.txt
```

`ADD <git-url>` leaves `.git` out by default; `ADD --keep-git-dir=true`
puts it back. Checked live: `/b/.git` was absent after a plain `ADD` of
a Git URL and `/k/.git` was present with the flag. Treat the flag like
`COPY .git`: use it only in a builder stage whose `.git` never reaches
the final image.

Cite: [Dockerfile reference — ADD --keep-git-dir](https://docs.docker.com/reference/dockerfile/#add---keep-git-dir).

**When NOT to apply.** Never. If a tool genuinely requires a `.git`
directory at build time (some `setuptools_scm` configurations,
`git-describe`-based version detection), use a multi-stage build: do the
git-aware work in a builder stage, then `COPY --from=builder` only the
computed artifacts into the final stage. The `.git/` directory must not
end up in the shipped image.
