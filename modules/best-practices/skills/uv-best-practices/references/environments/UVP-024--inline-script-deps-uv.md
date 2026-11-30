---
type: Best-Practice Rule
title: "PEP 723 inline scripts: manage deps with `uv add --script`, lock with `uv lock --script`"
description: "PEP 723 scripts: manage deps with `uv add --script`, lock with `uv lock --script`, and audit with `uv audit --script`. Inline metadata isolates the script from the project even without `--script`. Use the `uv run --script` shebang, and list scripts in Renovate's `pep723` patterns."
tags: [dependencies, reproducibility]
x-bp-when: scripts
---

**What.** Single-file Python scripts can declare their own
dependencies inline via [PEP 723](https://peps.python.org/pep-0723/)
script metadata blocks. uv has first-class support: add, lock, and
run the script as a self-contained unit, independent of any
surrounding project's `pyproject.toml` or `uv.lock`.

```bash
uv init --script analyze.py --python 3.12      # scaffold the metadata block
uv add --script analyze.py httpx pandas        # write deps into the block
uv lock --script analyze.py                    # produce analyze.py.lock
uv run --script analyze.py                     # run in an isolated env
```

See the [uv scripts guide](https://docs.astral.sh/uv/guides/scripts/).

**Why.** Hand-editing the inline metadata block works but is
fragile (the field is a TOML document embedded in `# ///` comments;
typos in the format produce confusing errors). And — critically —
PEP 723 scripts run in an **isolated environment that ignores the
surrounding project's lockfile**:

1. **Project deps are invisible inside the script env.** If `analyze.py` lives at the root of a uv project with `httpx` in `[project.dependencies]`, `uv run analyze.py` still won't have httpx available unless `analyze.py`'s inline block declares it. Dropping `--script` does not change this: "Scripts that declare inline metadata are automatically executed in environments isolated from the project" ([run docs](https://docs.astral.sh/uv/concepts/projects/run/#running-scripts)), and "the `--no-project` flag is not required" ([scripts guide](https://docs.astral.sh/uv/guides/scripts/#declaring-script-dependencies)). This is by design (scripts are portable; they should work checked out alone) but trips up users who expect "run script in this project" semantics. For project-aware execution, remove the `# /// script` block or make the script a `[project.scripts]` entry point.
2. **No lockfile by default.** `uv run --script` happily re-resolves on every cold cache, mirroring the `uvx <tool>` footgun (UVP-041). Pin the script's deps with `uv lock --script analyze.py`, which produces a sibling `analyze.py.lock` file. Commit the lockfile if the script is shared.
3. **Editing the metadata by hand drifts from intent.** `uv add --script` writes the spec uv expects to read back; hand-edits ("oh, I'll just tighten the version") often work but occasionally break the field encoding.

**How.**

```python
# analyze.py — managed by `uv add --script`
# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "httpx>=0.27",
#   "pandas>=2.2",
# ]
# ///
import httpx
import pandas as pd
# ... script body
```

```bash
# bump a dep
uv add --script analyze.py 'httpx>=0.28'

# refresh the lockfile
uv lock --script analyze.py
git add analyze.py analyze.py.lock

# run with the locked deps
uv run --script analyze.py

# upgrade-and-relock in one shot
uv lock --script analyze.py --upgrade-package httpx

# audit a locked script's dependencies against OSV (UVP-028)
uv audit --script analyze.py --locked --preview-features audit-command
```

To make a script executable, give it the documented shebang above its
inline block, then `chmod +x analyze.py` and run `./analyze.py`
([scripts guide](https://docs.astral.sh/uv/guides/scripts/#using-a-shebang-to-create-an-executable-file)):

```python
#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx>=0.27"]
# ///
```

If the repo uses Renovate, list each inline-metadata script in the
`pep723` manager's `managerFilePatterns`: Renovate cannot detect them,
so their dependencies otherwise never get update PRs. Renovate also does
not update the script's `.lock` file, so re-run `uv lock --script` by
hand after it bumps one
([Renovate guide](https://docs.astral.sh/uv/guides/integration/renovate/#inline-script-metadata)):

```json5
// renovate.json5
{
  pep723: {
    managerFilePatterns: ["scripts/**/*.py"],
  },
}
```

For a script that genuinely needs to import the surrounding project,
**don't give it inline metadata** — make it a project entry point
(`src/myapp/scripts/analyze.py` + a `[project.scripts]` entry) and
invoke via `uv run analyze`.

**When NOT to apply.** Scripts that need to import the parent
project — they belong in the project's package, not in a PEP 723
file. Also: throwaway one-liners where the cold-cache resolve cost
is negligible; the inline block is overhead for a five-line shell
replacement.
