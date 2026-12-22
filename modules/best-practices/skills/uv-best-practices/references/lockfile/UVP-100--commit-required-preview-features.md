---
type: Best-Practice Rule
title: Commit the preview features a `uv.lock` requires
description: When `uv.lock` lists `requires-preview-features`, enable the same features in committed `[tool.uv] preview-features`, so every consumer can read the lock.
tags: [lockfile, configuration]
x-bp-when: uv-settings
x-bp-requires: "uv>=0.13.13 (preview: lock-without-metadata)"
generated: {by: "process:rules-sweep", at: "2026-12-21T11:33:00.612594Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:26:19.064030Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
  - {by: "process:rules-sweep", at: "2026-12-21T11:33:00.612594Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
sources:
  - {id: "uv-preview", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/preview.md"}
  - {id: "uv-changelog-0-14", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/CHANGELOG.md"}
---

**What.** When `uv.lock` has a top-level `requires-preview-features`,
list the same features in `[tool.uv] preview-features` in the committed
`pyproject.toml` or `uv.toml`, not only in one job's `--preview-features`
flag or `UV_PREVIEW_FEATURES`. Don't adopt a preview that changes the
lock's structure (today `lock-without-metadata`) in a shared lock
casually.

**Why.** uv refuses to use a lock whose required previews are off. Every
teammate, bot and CI job without the feature enabled fails, not just the
one that wrote the lock. Observed on uv 0.14.0: after
`uv add --preview-features lock-without-metadata idna`, `uv.lock` held
`requires-preview-features = ["lock-without-metadata"]`, and `uv sync
--frozen`, `uv sync`, `uv lock` and `uv lock --upgrade` without the
feature each exited 1 with "The lockfile requires preview features that
are not enabled: `lock-without-metadata`", leaving `uv.lock` unchanged.
With `preview-features = ["lock-without-metadata"]` in `[tool.uv]`,
`uv sync --frozen` passed. uv records the requirement from 0.13.13 and
enforces it, `--frozen` included, from 0.13.11.

Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/concepts/preview.md
> If a preview feature changes the structure of your `uv.lock`, you can only install from that
> lockfile while the feature is active. To downgrade the lockfile, disable the feature and run
> `uv sync --refresh`.

Preview settings can live in `uv.toml` or under `[tool.uv]` in
`pyproject.toml` (same page). A reviewer can grep `uv.lock` for
`requires-preview-features` and compare it with the committed setting.

**How.**

```toml
# pyproject.toml
[tool.uv]
preview-features = ["lock-without-metadata"]   # matches uv.lock
```

To back a preview out, remove it from `preview-features` and run
`uv sync --refresh`; if uv can't read the locked packages without the
feature, run `uv sync --refresh --upgrade` to resolve everything again
(the same page). Observed on uv 0.14.0: removing the setting and running
`uv sync --refresh` re-resolved the project and left no
`requires-preview-features` in `uv.lock`. `--refresh --upgrade` was not
run. The `wheel-variants` preview also changes lock structure; it was not
run.

**When NOT to apply.** A repo whose `uv.lock` has no
`requires-preview-features` has nothing to commit; don't enable previews
speculatively. A throwaway lock only one person reads can keep the flag
local.
