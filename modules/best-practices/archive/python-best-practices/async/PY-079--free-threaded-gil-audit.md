---
type: Best-Practice Rule
title: "Free-threaded Python: audit `sys._is_gil_enabled()` and benchmark before production adoption"
description: Audit `sys._is_gil_enabled()` across your full dependency graph before adopting free-threaded Python (PEP 703 / 779, stable ABI on 3.15+) in production.
tags: [concurrency, performance, compatibility]
---

**What.** Free-threaded CPython (no GIL —
[PEP 703](https://peps.python.org/pep-0703/), officially supported as an
optional build since 3.14 via [PEP 779](https://peps.python.org/pep-0779/)
and further optimized in 3.15) is viable for CPU-bound multi-threaded
workloads, but requires explicit verification before production rollout. Stay
on the standard GIL-enabled build unless you have verified that
`sys._is_gil_enabled()` remains `False` after importing your entire
dependency tree and benchmarked a real end-to-end win.

```bash
# Standard build — default choice for I/O-bound and async services
python3.15

# Free-threaded build — opt-in; runs without the GIL
python3.15t                # ABI suffix `t` (also 3.14t)
```

**Why.** Three real operational checks as of 3.14/3.15:

1. **Single-threaded overhead.** Free-threaded CPython still carries single-threaded overhead vs. the standard build (~5–10% in 3.14, narrowing further in 3.15). For workloads that don't actually run Python threads in parallel — most web servers, async services, batch scripts — you pay that overhead for no throughput gain.
2. **C extensions silently re-enable the GIL.** A C extension built without `Py_mod_gil = Py_MOD_GIL_NOT_USED` causes the free-threaded interpreter to re-enable the GIL at import time, with only a `RuntimeWarning`. You think you're running GIL-free; you're not. Any new transitive dependency can re-introduce the GIL unless CI asserts `not sys._is_gil_enabled()`.
3. **Ecosystem support is maturing but uneven.** Major scientific and web packages ship `cp314t`/`cp315t` wheels, while smaller C extensions lag behind. Track support at <https://py-free-threading.github.io/>.

When you adopt free-threading, gate CI on `sys._is_gil_enabled() is False`
after importing the full app and benchmark against the standard build —
sometimes the GIL-disabled wins are smaller than expected because the
workload was I/O-bound or already releasing the GIL in C.

**How.** For evaluation and CI gating:

```bash
# Install a free-threaded interpreter
uv python install 3.15t

# Assert the GIL stays disabled after importing the full dependency graph
uv run --python 3.15t python -c "
import sys, myapp
assert not sys._is_gil_enabled(), 'a dependency re-enabled the GIL'
"
```

For libraries that want to declare free-threading support, add to
`pyproject.toml`:

```toml
[tool.cibuildwheel]
free-threaded-support = true     # if you ship C extensions via cibuildwheel
```

and in C extension modules:

```c
static PyModuleDef_Slot module_slots[] = {
    {Py_mod_gil, Py_MOD_GIL_NOT_USED},
    {0, NULL}
};
```

**When NOT to apply.** Two cases:

1. **Verified multi-threaded CPU-bound workloads.** Once your entire dependency graph passes `assert not sys._is_gil_enabled()` in CI, thread-safety tests pass under concurrent load, and benchmarks confirm a net win over the standard build, free-threaded CPython is ready to ship.
2. **Experimental / research environments.** Using `3.14t`/`3.15t` to test compatibility and file upstream reports is explicitly encouraged — just don't deploy it to production without the audit above.
