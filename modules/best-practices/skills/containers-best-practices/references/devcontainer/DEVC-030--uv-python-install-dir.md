---
type: Best-Practice Rule
title: Don't share uv's managed-Python install directory across dev containers by default
description: "Don't share uv's managed-Python install dir across dev containers by default: one container's `uv python uninstall` / `--reinstall` breaks every other container's venv. If shared, use its own volume (never inside the uv cache), an identical path, and never uninstall or reinstall."
tags: [caching, volumes]
x-bp-when: devcontainer
---

**What.** Keep `UV_PYTHON_INSTALL_DIR` per container. If you share it
anyway: give it its own volume (never inside the uv cache directory),
mount it at the identical path in every container, never run `uv python
uninstall` or `uv python install --reinstall` in any of them, and keep
`UV_PYTHON_BIN_DIR` per container. Sharing only `UV_PYTHON_CACHE_DIR`
(the download archives) is safe but saves no disk.

**Why.** Concurrent installs are safe: an install takes a lock
(`crates/uv-python-managed/src/managed.rs`), and concurrent installs
from two containers passed live (2026-11-21). The danger is removal. A
venv's `pyvenv.cfg` `home =` is an absolute path into the install
directory, so an uninstall or reinstall in one container deletes or
replaces the patch directory every other container's venv points at.
Live, the other container's venv python then reported "not found".
Inside the uv cache directory, `uv cache clean` removes the
interpreters along with everything else.

**How.** By default, mount nothing: the interpreters stay in the
image or the container's filesystem. If you share:

```jsonc
{
  "mounts": [
    "source=uv-python,target=/opt/uv-python,type=volume"   // not under the uv cache dir
  ],
  "containerEnv": {
    "UV_PYTHON_INSTALL_DIR": "/opt/uv-python"
  }
}
```

**When NOT to apply.** Images that use the base image's Python
(`UV_PYTHON_DOWNLOADS=0`, UV-007) have no managed installs to share.
