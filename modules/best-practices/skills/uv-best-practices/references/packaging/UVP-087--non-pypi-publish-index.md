---
type: Best-Practice Rule
title: Publish to a non-PyPI index through `[[tool.uv.index]]` `publish-url` and `uv publish --index`
description: Publish to a non-PyPI index with a `[[tool.uv.index]]` `publish-url` and `uv publish --index <name>`, not a bare `UV_PUBLISH_URL` (failing that, add `--check-url`).
tags: [publishing, configuration]
x-bp-when: publish
---

**What.** To publish to a private or third-party registry (AWS
CodeArtifact, Artifactory, a TestPyPI staging run), add a
`publish-url` to the registry's `[[tool.uv.index]]` entry and publish
with `uv publish --index <name>`. Do not point a bare
`UV_PUBLISH_URL` / `--publish-url` at the registry without a check
URL.

```toml
# pyproject.toml
[[tool.uv.index]]
name = "private-registry"
url = "https://registry.example.com/pypi/simple/"          # index (read) URL
publish-url = "https://registry.example.com/pypi/upload/"  # upload endpoint
explicit = true
```

```bash
uv publish --index private-registry   # or UV_PUBLISH_INDEX=private-registry
```

**Why.** A publish can fail partway, with some files uploaded and
some missing. PyPI accepts a re-upload of an identical file, so
re-running the command works there. Most other registries reject it,
so a bare retry fails on the files that already went up. With
`--index`, uv uses the index's `url` as the check URL: it checks the
registry before uploading, skips files that are identical to ones
already there, and handles parallel uploads of the same file. uv's
AWS CodeArtifact guide calls the bare `UV_PUBLISH_URL` method "not
preferable because uv cannot check if the package is already
published before uploading artifacts."

The index also lives in `pyproject.toml` next to the indexes used for
resolving (UVP-025), so the release script names the registry once
instead of carrying an upload URL.

See the [uv package guide](https://docs.astral.sh/uv/guides/package/#publishing-your-package)
and the [AWS CodeArtifact guide](https://docs.astral.sh/uv/guides/integration/aws/#publishing-packages).

**How.**

- Add `publish-url` to the existing `[[tool.uv.index]]` entry for the registry.
- In CI, replace `uv publish --publish-url …` / `UV_PUBLISH_URL=…` with `uv publish --index <name>`.
- `--index` reads `pyproject.toml`, so the publish job needs a checkout step (with `persist-credentials: false`). A publish job that only downloads `dist/` cannot use `--index`.
- If you cannot add the index to the project, keep `--publish-url` but add `--check-url <index url>` (the index URL, not the upload URL) to get the same skip-duplicates behavior.
- Keep credentials out of `pyproject.toml`: pass them with `UV_PUBLISH_USERNAME` / `UV_PUBLISH_PASSWORD`, `UV_PUBLISH_TOKEN`, or a keyring (UVP-025).

**When NOT to apply.** Publishing only to PyPI: plain `uv publish`
already targets PyPI's upload endpoint, and PyPI ignores identical
re-uploads.
