---
type: Best-Practice Rule
title: "`uvx` for one-shot tool execution; pin the version when correctness matters"
description: "`uvx` for one-shot tool execution: pin with `@<exact>` or `--from '<range>'`, because unpinned reuses a cached or installed version and tool commands ignore the project's `[tool.uv]`, `.python-version` and `requires-python`."
tags: [pinning, dev-environment]
x-bp-when: tools
generated: {by: "agent:claude-code", at: "2026-12-21T11:42:02.238795Z"}
verified:
  - {by: "process:rules-sweep", at: "2026-12-21T11:25:37.303249Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
  - {by: "agent:claude-code", at: "2026-12-21T11:42:02.238795Z", x-bp-against: "uv 0.14.0 (5fa93ac02c84)"}
sources:
  - {id: "changelog", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/CHANGELOG.md"}
  - {id: "guides-tools", resource: "https://github.com/astral-sh/uv/blob/5fa93ac02c84eea0a6dd6eb672562b94d79a75a6/docs/guides/tools.md"}
---

**What.** `uvx` (= `uv tool run`) executes a tool in a temporary
isolated environment without installing it. For one-shot or
infrequent use:

```bash
uvx ruff check .                          # unpinned — version depends on cache and installed tools
uvx 'ruff@0.17.3' check .                 # pinned — reproducible
uvx --from 'ruff>=0.17,<0.18' ruff check . # a range needs --from; @ takes only an exact version
uvx ruff@latest check .                   # explicit opt-in to the newest release; refreshes the cache
```

**Why.** Four real considerations:

1. **An unpinned `uvx ruff` is not "always latest".** uv's docs: "`uvx` will use the latest available version of the requested tool _on the first invocation_. After that, `uvx` will use the cached version of the tool unless a different version is requested, the cache is pruned, or the cache is refreshed", and "Once a tool is installed with `uv tool install`, `uvx` will use the installed version by default" ([uv tools concepts](https://docs.astral.sh/uv/concepts/tools/#tool-versions)). So the same unpinned command runs a stale version on a warm cache or a machine with an old `uv tool install`, and a new release on a cold CI cache. Either way two machines can disagree with no source change. For correctness-critical tools (linters that gate merges, formatters that produce diffs), pin. `@` accepts only an exact version ("the `@` syntax cannot be used for anything other than an exact version", [uv tools guide](https://docs.astral.sh/uv/guides/tools/#requesting-specific-versions)); `uvx 'ruff@>=0.6'` fails, so put a range in `--from`. Quote every specifier that contains `>`, `<`, `~`, `,` or an exclamation mark, in `--from`, `uv tool install` and `uv add` alike. Unquoted in bash, `uv tool install ruff>=0.4` passes only `ruff` to uv, writes stdout to a file named `=0.4`, exits 0 and installs the newest ruff with no constraint; a `<` makes bash fail instead (`0.4: No such file or directory`). uv's own tools docs printed these commands unquoted until 0.14.0 ([upgrading tools](https://docs.astral.sh/uv/guides/tools/#upgrading-tools)). Observed on uv 0.14.0 in bash: `uv tool install ruff>=0.4` exited 0, installed ruff and left an empty `=0.4` file; `uv tool install ruff<0.4` exited 1 with `0.4: No such file or directory`.
2. **`uvx` doesn't pollute global tool state.** Compared to `uv tool install`, there's no entry in `~/.local/share/uv/tools/` and no shim in `~/.local/bin/`. Good for genuinely one-shot use (`uvx cookiecutter gh:org/template`), and avoids the "I installed it once and now I have a stale version everywhere" problem.
3. **`uvx` runs in isolation — it doesn't see your project.** If you `uvx pytest`, it won't import your project's source. This is the right behavior for project-agnostic tools but the wrong behavior for project-context tools (UVP-040). The uv docs are explicit: "If you are running a tool in a project and the tool requires that your project is installed, you'll want to use `uv run` instead of `uvx`." ([uv tools guide](https://docs.astral.sh/uv/guides/tools/))
4. **`uvx` and `uv tool install` ignore the project's uv config and Python pin.** "For `tool` commands, which operate at the user level, local configuration files will be ignored. Instead, uv will exclusively read from user-level configuration (e.g., `~/.config/uv/uv.toml`) and system-level configuration (e.g., `/etc/uv/uv.toml`)" ([configuration files](https://docs.astral.sh/uv/concepts/configuration-files/)). Tool environments also "ignore non-global Python version requests like `.python-version` files and the `requires-python` value from a `pyproject.toml`" ([uv tools concepts](https://docs.astral.sh/uv/concepts/tools/#python-versions)). So a `[tool.uv]` `constraint-dependencies = ["ruff==0.17.3"]` has no effect on `uvx ruff`, and `uvx` cannot see an index declared only in `pyproject.toml`. Put what a tool run needs on the command line (`@<version>`, `--from`, `--constraint`, `--index`, `--python`) or in a user- or system-level `uv.toml`.

**How.**

```bash
# one-shot scaffolding
uvx cookiecutter@2.6.0 gh:cookiecutter/cookiecutter-pypackage

# CI lint — pinned for reproducibility, no install step needed
uvx 'ruff@0.17.3' check .
uvx 'ruff@0.17.3' format --check .

# don't accidentally use uvx for project tools:
uvx pytest                          # WRONG — runs in isolation, can't import project
uv run pytest                       # RIGHT — runs in project venv
```

In CI workflows where `uvx` is the right call:

```yaml
# Lint with explicit version pin (the version lives in the workflow, not in someone's tool dir)
- run: uvx 'ruff@0.17.3' check .
- run: uvx 'ruff@0.17.3' format --check .
```

To keep one version for both local runs and CI, put the tool in a
dependency group and call it with `uv run` (UVP-040); `[tool.uv]`
settings do not reach `uvx`.

Note on package vs executable names (uv ≥0.7.0): if the `foo` package
provides no `foo` executable, `uvx foo` exits 1 with
`` Package `foo` does not provide any executables. `` instead of
silently falling back to `PATH`
([uv 0.7.0 changelog](https://github.com/astral-sh/uv/blob/main/changelogs/0.7.x.md)).
Use `--from` whenever the binary name differs from the package name
(`uvx --from python-lsp-server pylsp`).

**When NOT to apply.** Tools that need to see your project's source
(use `uv run`, UVP-021). Tools that are invoked frequently enough
that the cold-cache fetch cost matters (use `uv tool install` with a
pinned version).
