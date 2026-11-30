---
type: Best-Practice Rule
title: Never pass `--break-system-packages`; create a virtual environment
description: Never work around `externally-managed-environment` with `--break-system-packages` / `PIP_BREAK_SYSTEM_PACKAGES=1`; create a virtual environment instead.
tags: [dependencies, dev-environment]
---

**What.** When pip refuses with `error: externally-managed-environment`
(PEP 668), create a virtual environment and install there. Never
work around the refusal with `pip install --break-system-packages`
or `PIP_BREAK_SYSTEM_PACKAGES=1` in scripts, Dockerfiles, CI or
READMEs.

```bash
# WRONG
pip install --break-system-packages httpx

# RIGHT
python3 -m venv .venv
.venv/bin/pip install httpx
```

**Why.** pytest's [good practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html)
note that many systems, such as recent Debian, Ubuntu and Fedora
releases, refuse a plain `pip install` outside a virtual environment,
and say: "Do not work around this with `--break-system-packages`,
which can break tools of your operating system; create a virtual
environment instead." uv-managed interpreters carry the same marker:
pip 26.3 against uv's CPython 3.15.2 stopped with

```text
error: externally-managed-environment

× This environment is externally managed
╰─> This Python installation is managed by uv and should not be modified.
```

and with `PIP_BREAK_SYSTEM_PACKAGES=1` set, the same `--dry-run`
went through (`Would install six-1.17.0`), so the variable removes
the guard just as the flag does.

**How.** Use a venv (`python3 -m venv .venv`), `uv venv` / `uv sync`,
or `uv tool install` / `pipx` for command-line tools. Find existing
workarounds with:

```bash
grep -rnE 'break-system-packages|PIP_BREAK_SYSTEM_PACKAGES' .
```

**When NOT to apply.** A throwaway single-purpose container whose
distro Python tooling is never used. Even there a venv stays the
default (see `containers-best-practices`).
