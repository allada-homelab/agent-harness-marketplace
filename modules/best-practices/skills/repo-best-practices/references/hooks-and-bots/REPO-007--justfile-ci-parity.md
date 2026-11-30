---
type: Best-Practice Rule
title: justfile/task-runner recipes track CI 1:1, each with generated `--list` help text enforced by a test
description: Make every CI step call a `just` recipe, have `just check` run them all, and enforce parity plus `just --list` help text with a test.
tags: [ci, dev-environment]
x-bp-when: just
---

**What.** Route every CI verification step through a `just` recipe (e.g.
`just test`, `just lint`), group all local-capable CI recipes under
`just check`, and enforce with a test that every CI `just <recipe>` exists,
belongs to `just check`, and has a `just --list` doc comment.

**Why.** Inline commands duplicated in `.github/workflows/*.yml` inevitably
drift from what developers run locally, turning CI into a slow discovery
loop. Parsing recipes with `just --dump --dump-format=json` (rather than
ad-hoc regexes over the `justfile`) handles attributes (`[private]`,
`[group(...)]`, `[doc(...)]`), parameters, and multiline dependencies
accurately.
Source: https://github.com/casey/just/blob/1.58.0/README.md

> Comments immediately preceding a recipe will appear in `just --list`:

**How.** Example `justfile` (adapt the commands to your language toolchain):

```just
# Fail if lockfile is out of date with manifests
lock-check:
    uv lock --check

# Run every pre-commit hook on every file
hooks:
    uv run --frozen pre-commit run --all-files --show-diff-on-failure

# Run static type checking
typecheck:
    uv run --frozen basedpyright

# Run test suite with coverage gate
test:
    uv run --frozen coverage run -m pytest
    uv run --frozen coverage report

# Everything CI runs
check: lock-check hooks typecheck test
```

The workflow invokes the recipes (named or multi-line steps are both fine):

```yaml
      - name: Check lockfile
        run: just lock-check
      - name: Run pre-commit hooks
        run: just hooks
      - name: Typecheck
        run: just typecheck
      - name: Test
        run: just test
```

A parity test discovers the repo root dynamically, parses the workflow YAML
with PyYAML (handling named and multi-line `run:` blocks), and queries
`just --dump --dump-format=json`:

```python
import json
import re
import subprocess
from pathlib import Path

import yaml

JUST_INVOCATION = re.compile(r"(?:^|[;&|]\s*|(?:uv\s+run\s+(?:--\S+\s+)*))just\s+([a-z][a-z0-9-]*)\b")


def repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "justfile").is_file() and (parent / ".git").exists():
            return parent
    raise FileNotFoundError("Could not locate repository root containing justfile and .git")


def just_dump(root: Path) -> dict:
    proc = subprocess.run(
        ["just", "--justfile", str(root / "justfile"), "--dump", "--dump-format=json"],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(proc.stdout)


def ci_recipes(workflow_path: Path) -> list[str]:
    workflow = yaml.safe_load(workflow_path.read_text())
    found: list[str] = []
    for job in (workflow.get("jobs") or {}).values():
        for step in job.get("steps") or []:
            run_cmd = step.get("run")
            if not isinstance(run_cmd, str):
                continue
            for line in run_cmd.splitlines():
                if m := JUST_INVOCATION.search(line.strip()):
                    found.append(m.group(1))
    return found


def check_runs(dump: dict) -> set[str]:
    check = dump["recipes"]["check"]
    deps = {d["recipe"] for d in check.get("dependencies", [])}
    body_text = "\n".join(
        "".join(part if isinstance(part, str) else "" for part in line)
        for line in check.get("body", [])
    )
    return deps | set(re.findall(r"\bjust\s+([a-z][a-z0-9-]*)", body_text))


def test_every_public_recipe_has_list_help() -> None:
    dump = just_dump(repo_root())
    undocumented = [
        name
        for name, recipe in dump["recipes"].items()
        if not recipe.get("private") and not recipe.get("doc")
    ]
    assert undocumented == []


def test_ci_steps_are_existing_recipes() -> None:
    root = repo_root()
    defined = set(just_dump(root)["recipes"])
    used = ci_recipes(root / ".github/workflows/ci.yml")
    assert used, "ci.yml should run its checks through just recipes"
    assert [name for name in used if name not in defined] == []


def test_check_recipe_runs_everything_ci_runs() -> None:
    root = repo_root()
    ci = set(ci_recipes(root / ".github/workflows/ci.yml"))
    assert ci <= check_runs(just_dump(root))
```

Pin `just` consistently across developer environments and CI (e.g.
`rust-just` in dev dependencies, `mise.toml`, or a pinned release binary).

**When NOT to apply.** CI steps that genuinely cannot run locally
(artifact publishing, OIDC deploy credentials, multi-OS matrix packaging)
stay outside `just check` — document why in the recipe comment or keep them
in a separate release workflow.
