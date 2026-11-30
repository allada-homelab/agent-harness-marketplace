---
type: Best-Practice Rule
title: Pass `encoding="utf-8"` on text I/O (<3.15) and `check=True, timeout=` on `subprocess.run`
description: Pass `encoding="utf-8"` explicitly on text I/O when supporting Python <3.15 (`PLW1514`), and pass `check=True, timeout=...` (never `shell=True` with untrusted input) to `subprocess.run`.
tags: [compatibility, timeouts, error-handling]
---

**What.** Always pass `encoding="utf-8"` explicitly to `open()`,
`Path.read_text()`, and `Path.write_text()` in code that supports Python
<3.15 (ruff `PLW1514`), and invoke external processes with an argument
sequence plus `check=True` and an explicit `timeout=` — never
`shell=True` with interpolated or untrusted input.

**Why.** Two common silent runtime bugs:

1. **Locale-dependent file encoding (<3.15).** Before PEP 686 makes UTF-8 the default in Python 3.15, omitting `encoding=` uses the OS locale (`cp1252` on Windows, `ASCII` in minimal containers without `LC_ALL`), raising `UnicodeDecodeError` or silently corrupting non-ASCII text on another host.
2. **Silent subprocess failure, hangs, and command injection.** `subprocess.run(["git", ...])` without `check=True` silently ignores non-zero exit codes; without `timeout=`, a wedged child process hangs the worker or CI job forever; `shell=True` with f-strings turns metacharacters in filenames or user arguments into arbitrary command execution (ruff `S602`/`S603`).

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
omit `check=True` only when you explicitly branch on `result.returncode`
immediately afterward.
