---
type: Best-Practice Rule
title: Pass `encoding="utf-8"` on text I/O (<3.15) and `check=True, timeout=` on `subprocess.run`
description: Pass `encoding="utf-8"` explicitly on text I/O when supporting Python <3.15 (`PLW1514`), and pass `check=True, timeout=...` (never `shell=True` with untrusted input) to `subprocess.run`.
tags: [compatibility, timeouts, error-handling]
generated: {by: "agent:claude-code", at: "2026-12-30T20:33:20.373353Z"}
verified:
  - {by: "process:defect-fix", at: "2026-12-21T04:33:49.866983Z", x-bp-against: "CPython 3.15.3 docs; LC_ALL=C run on Python 3.14.11"}
sources:
  - {id: "cpython-os-utf8-mode", resource: "https://github.com/python/cpython/blob/3c3c05ec04b6/Doc/library/os.rst"}
  - {id: "cpython-windows-utf8-mode", resource: "https://github.com/python/cpython/blob/3c3c05ec04b6/Doc/using/windows.rst"}
  - {id: "cpython-whatsnew-3-15", resource: "https://github.com/python/cpython/blob/3c3c05ec04b6/Doc/whatsnew/3.15.rst"}
---

**What.** Always pass `encoding="utf-8"` explicitly to `open()`,
`Path.read_text()`, and `Path.write_text()` in code that supports Python
<3.15 (ruff `PLW1514`), and invoke external processes with an argument
sequence plus `check=True` and an explicit `timeout=` — never
`shell=True` with interpolated or untrusted input.

**Why.** Two common silent runtime bugs:

1. **Locale-dependent file encoding (<3.15).** Before PEP 686 makes UTF-8 the default in Python 3.15, omitting `encoding=` uses the locale's encoding whenever UTF-8 mode is off, which is the default on Windows (the ANSI code page, such as `cp1252`) and on POSIX hosts with a non-ASCII legacy locale (`LANG=en_US.ISO-8859-1`), raising `UnicodeDecodeError` or silently corrupting non-ASCII text on another host. A minimal Linux container with no locale set does not hit this: CPython treats the legacy `C`/`POSIX` locale as a trigger for UTF-8 mode, so `LC_ALL=C` still gives `utf-8` (Python 3.14.11: `locale.getpreferredencoding()` returned `utf-8` with `sys.flags.utf8_mode` `1`).
2. **Silent subprocess failure, hangs, and command injection.** `subprocess.run(["git", ...])` without `check=True` silently ignores non-zero exit codes (ruff `PLW1510`); without `timeout=`, a wedged child process hangs the worker or CI job forever; `shell=True` with f-strings turns metacharacters in filenames or user arguments into arbitrary command execution (ruff `S602`).

**How.**

```python
from pathlib import Path
import subprocess

text = Path("config.toml").read_text(encoding="utf-8")
Path("out.txt").write_text(text, encoding="utf-8")

result = subprocess.run(
    ["git", "rev-parse", "--short", "HEAD"],
    check=True,
    capture_output=True,
    text=True,
    encoding="utf-8",
    timeout=10,
)
commit = result.stdout.strip()
```

**When NOT to apply.** Binary I/O (`"rb"` / `"wb"` / `read_bytes()`), or
files whose format explicitly requires another encoding (e.g., UTF-16
BOM CSVs — still pass that encoding explicitly). For `subprocess.run`,
leave out `check=True` only when you branch on `result.returncode`
immediately afterward, and then write `check=False`, which `PLW1510`
accepts as a decision.
