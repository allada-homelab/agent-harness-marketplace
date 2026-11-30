---
type: Best-Practice Rule
title: "Mark never-published internal packages `Private :: Do Not Upload`"
description: "Mark internal packages that must never be published with the `Private :: Do Not Upload` classifier (it protects PyPI only)."
tags: [packaging, publishing]
x-bp-when: packaged
---

**What.** Give every internal package that has a `[build-system]` but
must never reach public PyPI the `Private :: Do Not Upload`
classifier:

```toml
[project]
name = "acme-billing"
classifiers = ["Private :: Do Not Upload"]
```

**Why.** A packaged project can be published by one mistaken
`uv publish` (a wrong environment, a stray token, a copied release
script). With this classifier, PyPI rejects the upload, so internal
code doesn't leak to the public index under your account.

The classifier protects **PyPI only**. uv's docs: it "does not affect
security or privacy settings on alternative registries." Pair it with
per-project PyPI API tokens (UVP-027): without a token matching the
project, it can't be accidentally published.

See [Preventing publish to PyPI](https://docs.astral.sh/uv/concepts/projects/build/#preventing-publish-to-pypi).

**How.**

- Add the classifier to each internal package's `[project] classifiers`; in a workspace, to each internal member.
- Review check: a `pyproject.toml` with a `[build-system]`, no public release workflow, and no `Private :: Do Not Upload` classifier.
- Remove the classifier in the same change that makes the package public.

**When NOT to apply.** Packages that are published to PyPI, and
projects without a `[build-system]` that are never built into
distributions (a virtual project, `tool.uv.package = false`).
