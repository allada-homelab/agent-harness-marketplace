---
type: Best-Practice Rule
title: "Omit `cache-to: type=gha` in workflows with read-only cache access"
description: "In workflows with read-only Actions cache access (`issue_comment`, `pull_request_target`, `pull_request` `types: [closed]`), keep `cache-from: type=gha`, omit `cache-to`, and fill the cache from a default-branch `push` workflow. Don't mask `failed to reserve cache` with `ignore-error=true`."
tags: [caching, ci, permissions]
x-bp-when: ci-build
---

**What.** Workflows triggered by `issue_comment`, `pull_request_target`,
or `pull_request` with `types: [closed]` (on merge) run in the
default-branch context with **read-only** Actions cache access by
default. In those workflows keep `cache-from: type=gha`, omit
`cache-to`, and fill the cache from a workflow that has write access,
such as a `push` workflow on the default branch. Do not hide the
failure with `ignore-error=true`.

**Why.** The export fails with `failed to reserve cache` "even after the
image has been built and pushed", so the job goes red after the publish
happened. `ignore-error=true` "suppresses all cache export errors, not
only access errors" and still saves nothing, so the cache never fills
and real export errors on other workflows go silent too. Only the
caches of the current branch, the base branch and the default branch
are readable, so a default-branch `push` workflow is the cache every
other run can use. Granting write access to untrusted triggers through
GitHub's `cache-mode` setting is workflow policy (repo-best-practices)
and opens cache poisoning.

**How.**

```yaml
# .github/workflows/pr-comment-build.yml — triggered by issue_comment
- uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
  with:
    cache-from: type=gha
    # no cache-to: this trigger has read-only cache access

# .github/workflows/build.yml — on: push: branches: [main]
- uses: docker/build-push-action@c3c9e263c25d99ce0380d002d59b67737d91b0dc # v7.4.0
  with:
    cache-from: type=gha
    cache-to: type=gha,mode=max
```

For builds after a merge, trigger on `push` to the target branch instead
of `pull_request` with `types: [closed]`.

Cite: [GitHub Actions cache — cache write restrictions](https://docs.docker.com/build/ci/github-actions/cache/#cache-write-restrictions),
[GitHub Actions cache backend — scope](https://docs.docker.com/build/cache/backends/gha/#scope).

**When NOT to apply.** Regular `pull_request` runs on a merge ref and
default-branch `push` runs, which keep read-write cache access. Workflows
that don't use `type=gha`.
