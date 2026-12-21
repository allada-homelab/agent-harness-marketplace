---
type: Best-Practice Rule
title: Route a PyPI mirror or cooldown proxy through `[[proxy-index]]`, not a replaced default index
description: When a repo commits `uv.lock` and resolves through an internal PyPI mirror, declare the mirror as a `proxy-index` with `proxy-for`, not a bare `UV_DEFAULT_INDEX` or `default = true` index, so the lock keeps upstream URLs.
tags: [supply-chain, lockfile, configuration]
x-bp-when: private-index
x-bp-requires: "uv>=0.13.10 (preview: proxy-index)"
generated: {by: "process:rules-sweep", at: "2026-12-21T11:32:21.005574Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:32:14.973569Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
  - {by: "process:rules-sweep", at: "2026-12-21T11:32:21.005574Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
---

**What.** When a repo commits `uv.lock` and some contributors resolve
through an internal PyPI mirror or cooldown proxy, declare the mirror as
`[[tool.uv.proxy-index]]` in `pyproject.toml` (`[[proxy-index]]` in
`uv.toml`, or `UV_PROXY_INDEX`) with `proxy-for` naming the upstream index.
Do not make the mirror the default index with a bare `UV_DEFAULT_INDEX` or
`default = true`. Proxy indexes are a preview feature: pass
`--preview-features proxy-index` or set `preview-features = ["proxy-index"]`.

**Why.** A mirror set as the default index is recorded as the lock's
registry. Observed on uv 0.14.0 with a local static simple index serving
one wheel: `UV_DEFAULT_INDEX=<mirror> uv lock` wrote
`source = { registry = "<mirror>/simple/" }` and the wheel URL under the
mirror. The same lock made with a proxy index recorded
`source = { registry = "https://pypi.org/simple" }` and
`https://files.pythonhosted.org/packages/…` file URLs, while resolution
and downloads went through the mirror. A lock holding mirror URLs works
only on the mirror's network. Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/indexes.md

> Proxy indexes route package resolution and downloads through an alternative registry without changing the upstream index and package download URLs recorded in lockfiles.

Caveats from the same page:

1. **The proxy must block downloads itself.** "When downloading a file recorded in `uv.lock`, uv rewrites its URL to use the proxy without looking it up in the proxy's package listing. Hiding the file from the listing does not block the download: the proxy must reject the download itself." A cooldown proxy that only hides new versions from its listing does not stop a locked file.
2. **File paths must match.** Package files must have the same path after each index's `artifact-base-url`; uv does not check the upstream path when locking, so a proxy that changes it can produce a lock that works only through the proxy. Check with a frozen install without the proxy, in a fresh environment with an empty cache.
3. **Older clients.** Before sharing a migrated lock, upgrade clients that predate the feature or confirm they can reach `files.pythonhosted.org`: versions that ignore `UV_PROXY_INDEX` still resolve against the mirror, but `uv sync --frozen` downloads from the URLs in the lockfile, and `uv lock` can write the mirror URLs back.

Not run live: the proxy-rejects-download and frozen-install-without-proxy
behaviors; they rest on the docs.

**How.** In the user-level `uv.toml` (or the project `pyproject.toml` as
`[[tool.uv.proxy-index]]`):

```toml
[[proxy-index]]
name = "mirror"
url = "https://proxy.example.com/simple/"
artifact-base-url = "https://proxy.example.com/files/"
proxy-for = "https://pypi.org/simple/"
```

`artifact-base-url` is required: observed on uv 0.14.0, omitting it fails
with "missing field `artifact-base-url`". Without the preview flag uv
warns "Proxy indexes are experimental and may change without warning";
with it the warning is gone. uv 0.13.8 rejects the table entirely (parse
error), so keep it in the environment if an older uv reads the same file.
The environment form:

```bash
export UV_PROXY_INDEX=mirror=https://proxy.example.com/simple/
export UV_PROXY_INDEX_MIRROR_PROXY_FOR=https://pypi.org/simple/
export UV_PROXY_INDEX_MIRROR_ARTIFACT_BASE_URL=https://proxy.example.com/files/
```

If `UV_DEFAULT_INDEX` already points at the mirror, the docs let you keep
it, provided you also declare the proxy and set
`UV_DEFAULT_INDEX_IS_PROXY=1`. Observed on uv 0.14.0: with that
environment, `uv lock` wrote the upstream registry and
`files.pythonhosted.org` URLs. Named indexes (UVP-025) are the right tool
for a private index that is a real source; this rule is for a mirror of an
index you already use.

**When NOT to apply.** Repos that do not commit `uv.lock`, or where every
contributor and CI runner uses the same mirror and the lock never leaves
that network. A private index that hosts packages found nowhere else is a
named index (UVP-025), not a proxy. Skip it where the preview status is
unacceptable until the feature stabilizes.
