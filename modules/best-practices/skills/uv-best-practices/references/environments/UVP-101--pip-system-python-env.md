---
type: Best-Practice Rule
title: Use `UV_PIP_SYSTEM_PYTHON`, not the deprecated `UV_SYSTEM_PYTHON`
description: Select the system interpreter for `uv pip` with `UV_PIP_SYSTEM_PYTHON`; `UV_SYSTEM_PYTHON` is deprecated in uv 0.14.0, so set both while older uv is supported.
tags: [configuration, ci]
x-bp-when: env-overrides
x-bp-requires: uv>=0.14.0
generated: {by: "process:rules-sweep", at: "2026-12-21T11:32:21.154885Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:32:15.115706Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
  - {by: "process:rules-sweep", at: "2026-12-21T11:32:21.154885Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
---

**What.** In CI workflows, Dockerfiles and env files, select the system
interpreter for `uv pip` with `UV_PIP_SYSTEM_PYTHON=1`, not
`UV_SYSTEM_PYTHON=1`. While the repo still supports uv older than 0.14.0
(uv unpinned, or pinned below 0.14), set both to the same value.

**Why.** uv 0.14.0 deprecated the old name. Source: https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/CHANGELOG.md

> We've renamed the variable to `UV_PIP_SYSTEM_PYTHON`. uv now warns when it uses `UV_SYSTEM_PYTHON`. … To support older versions of uv, you can set both variables to the same value without triggering a deprecation warning. A future version of uv will ignore `UV_SYSTEM_PYTHON`.

Once it is ignored, `uv pip install` in CI and images stops targeting the
system interpreter and fails for lack of a virtual environment. Observed
on uv 0.14.0: `UV_SYSTEM_PYTHON=1 uv pip list` prints "The
`UV_SYSTEM_PYTHON` environment variable is deprecated and will be removed
in a future release. Use `UV_PIP_SYSTEM_PYTHON` instead." and then "Using
Python 3.12.3 environment at: /usr"; with `UV_PIP_SYSTEM_PYTHON=1` alone,
or both set, there is no warning and the same `/usr` environment is used.
Observed on uv 0.13.8: `UV_PIP_SYSTEM_PYTHON=1` alone is ignored (uv
picked a uv-managed interpreter, not `/usr`), while `UV_SYSTEM_PYTHON=1`
selected `/usr`; that is why both are needed until older uv is dropped.

**How.** The integration guides (github.md, gitlab.md, docker.md at the
pinned commit) now show only the new name. While older uv is in use:

```yaml
# GitHub Actions
env:
  UV_PIP_SYSTEM_PYTHON: 1
  UV_SYSTEM_PYTHON: 1   # drop once every runner has uv >= 0.14.0
```

```dockerfile
ENV UV_PIP_SYSTEM_PYTHON=1
```

For one invocation, `--system` selects the system interpreter and
`--no-system` opts out.

**When NOT to apply.** Projects that use the uv project interface
(`uv sync`, `uv run`) and never `uv pip`: they need neither variable (see
UVP-084 for why to avoid `uv pip` in a project). Repos that still run
uv older than 0.14.0 and cannot set both keep only `UV_SYSTEM_PYTHON`.
