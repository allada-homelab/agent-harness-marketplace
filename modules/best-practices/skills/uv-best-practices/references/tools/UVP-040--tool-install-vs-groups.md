---
type: Best-Practice Rule
title: Project-workflow tools → `[dependency-groups]`. Personal cross-project CLIs → `uv tool install`
description: Project-workflow tools → `[dependency-groups]`. Personal cross-project CLIs → `uv tool install`.
tags: [dependencies, dev-environment]
x-bp-when: tools
---

**What.** Pick the install path by one test: is the tool part of *this
project's* workflow (CI steps, git hooks, task-runner recipes, the
commands the README tells contributors to run)?

| Tool category | Examples | Install via |
|---|---|---|
| Part of this project's workflow, whether or not it imports the project | `pytest`, `mypy`, `pyright`, `coverage`, `ruff`, `pre-commit` | `uv add --dev <tool>` (or another `[dependency-groups]` group) |
| Personal CLI one developer uses across many projects | `cookiecutter`, `httpie`, `ipython` for ad-hoc shells | `uv tool install <tool>` (or `uvx`, UVP-041) |

**Why.** This is the **single most common "works locally, fails in
CI"** cause for uv projects:

- Developer runs `uv tool install ruff` once on their laptop. `ruff` lands in `~/.local/share/uv/tools/ruff/` with a `~/.local/bin/ruff` shim. Works fine.
- CI clones the repo and runs `uv sync --locked` followed by `uv run ruff check .`. `ruff` is not in the project's lockfile — it was installed *globally* on the developer's machine. CI fails: "ruff: command not found." The developer says "works on my machine."

Same failure for any team member: a second developer clones the
repo, `uv sync`, `uv run ruff check .` — fails. They have to know
to `uv tool install ruff` separately, with no documentation
prompting them to.

The fix: any tool that's part of the project's *expected workflow*
(linter the team uses, type-checker, test runner) goes in
`[dependency-groups]` so the lockfile pins it and everyone gets the
same version with one `uv sync`.

That includes tools that never import the project. `pre-commit`
manages its own hook environments, but the project's CI and hooks still
depend on its version: in a dependency group, `uv.lock` pins it and the
dependency bot updates it with every other pin (REPO-002,
[hooks and bots](../../../repo-best-practices/references/hooks-and-bots/REPO-002--dependency-bot-cooldown.md)).
A `uv tool install` pin lives outside the lockfile, so nothing updates it
and nothing checks it (UVP-042). uv's own docs frame `uv tool install` as
a convenience for a tool you use often ("install it to a persistent
environment and add it to the `PATH` instead of invoking `uvx`
repeatedly", [uv tools guide](https://docs.astral.sh/uv/guides/tools/)),
not as the home for a project's tooling.

**How.**

```bash
# project-workflow tools — pinned in pyproject.toml + uv.lock
uv add --dev pytest pytest-cov ruff mypy pre-commit
# now `uv run pytest` and `uv run pre-commit run --all-files` work everywhere

# personal CLIs — your machine only, version-pinned
uv tool install 'cookiecutter==2.6.0'
```

In CI:

```yaml
# every workflow tool comes from the lockfile — nothing installed ad hoc
- run: uv sync --locked --dev
- run: uv run pytest
- run: uv run ruff check .
- run: uv run mypy src/
- run: uv run pre-commit run --all-files
```

A useful self-check: ask "if a new contributor clones this repo,
runs `uv sync`, can they run all the project commands they're
supposed to?" If the answer requires "first they have to install
ruff globally," ruff is in the wrong place.

**When NOT to apply.** Genuinely user-level utilities the *human*
uses across many projects (`httpie`, `ranger`, `ipython` for ad-hoc
shells) — those belong in `uv tool install` because they're not
tied to any one project. The rule targets project-workflow tools that
masquerade as global. A tool whose dependencies conflict with the
project's can't share its environment; run it with a pinned
`uvx <tool>@<version>` in CI instead (UVP-041).
