---
type: Best-Practice Rule
title: PEP 723 inline script metadata for standalone scripts
description: Use PEP 723 inline script metadata (`# /// script` block) for standalone scripts with deps; see `UVP-024` for `uv run --script` and lock workflows.
tags: [dependencies, reproducibility]
---

**What.** For single-file scripts that have dependencies, declare
those dependencies inline using
[PEP 723](https://peps.python.org/pep-0723/) script metadata.
Modern runners (`uv run`, `pipx run`) consume the block and create
an ephemeral environment automatically — no `requirements.txt`, no
separate venv, no `pip install` step:

```python
#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "httpx>=0.27",
#   "rich",
# ]
# ///

import httpx
from rich.console import Console

console = Console()
resp = httpx.get("https://httpbin.org/json")
console.print_json(data=resp.json())
```

Run it:

```bash
uv run scrape.py            # uv reads the block, makes a venv, runs
chmod +x scrape.py && ./scrape.py   # via shebang
pipx run scrape.py          # pipx also supports the block
```

**Why.** The pre-PEP-723 alternatives are noticeably worse for
small tools:

1. **Bare `pip install` + manual venv.** Every new clone of the script needs the user to `pip install httpx rich` somewhere — locally, in a venv, in user site-packages. No isolation; pollutes whatever environment is active.
2. **A `requirements.txt` next to a `.py` file.** Two files, no manifest tying them together, and the user still has to know to `pip install -r` before running.
3. **Wrapping in a package.** Setting up `pyproject.toml`, src layout, build backend — wildly overkill for a 40-line scraping script.

PEP 723 collapses the script + its requirements into one
self-contained file. The first run pays a one-time resolve cost;
subsequent runs are cached. The script can be moved between
machines, pasted into a Gist, or attached to a ticket and it still
runs deterministically wherever uv is installed.

The metadata format is parseable by any tool that follows the PEP:
the block starts with `# /// script`, ends with `# ///`, and the
content between is TOML. `uv init --script foo.py` scaffolds a new
script with the block populated.

**Boundary.** This rule covers the **metadata format** (when to
use it, what shape it takes). The mechanics of running scripts
with uv — `uv run --script`, lockfile-for-scripts (`uv lock
--script`), environment caching — live in
[`uv-best-practices`](../../../uv-best-practices/). When advising
"use PEP 723," point at this rule; for "how does `uv run`
actually resolve this," point at uv-best-practices.

**How.**

```bash
# Scaffold a new script
uv init --script extract.py

# Add a dependency to an existing script
uv add --script extract.py httpx
```

```python
# extract.py
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "httpx>=0.27",
#   "click>=8",
# ]
# ///

import click, httpx

@click.command()
@click.argument("url")
def main(url: str) -> None:
    resp = httpx.get(url)
    click.echo(resp.text)

if __name__ == "__main__":
    main()
```

The PEP 723 fields mirror a subset of `[project]` from
`pyproject.toml`: `requires-python`, `dependencies`. Pinned
versions are encouraged for reproducibility; ranges (`httpx>=0.27`)
are fine when the script is robust to minor-version drift.

**When NOT to apply.** Three cases:

1. **Anything that's not a single file.** If your "script" has imported `helpers.py` siblings, it's a package; use a real `pyproject.toml`.
2. **Scripts that run inside an already-curated environment** (CI workers, Docker containers with pre-installed deps). The block adds no value — the environment is fixed elsewhere.
3. **Libraries.** A library is published to PyPI; its dependencies belong in `pyproject.toml`. PEP 723 is for executable scripts, not library code.
