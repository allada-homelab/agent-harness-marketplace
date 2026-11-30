---
type: Best-Practice Rule
title: Profile with `scalene`, `py-spy`, or `profiling.sampling` before reaching for C / mypyc / Rust
description: Profile with `profiling.sampling` (Python 3.15+ stdlib Tachyon), `scalene` (local CPU + memory + native time), or `py-spy` (live sampling, pinned `uvx`) *before* reaching for `mypyc`, Cython, or Rust extensions.
tags: [performance]
---

**What.** When a pure-Python workload is too slow, **measure
first**. Reach for [`scalene`](https://github.com/plasma-umass/scalene)
for line-level local profiling (CPU + memory + native-time
attribution), [`py-spy`](https://github.com/benfred/py-spy) for
low-overhead sampling against running production processes, or — on
Python 3.15+ — the stdlib `profiling.sampling` (Tachyon, PEP 799)
profiler with zero extra install. Only *after* the profile points at
a specific hot path should you consider `mypyc`, Cython, or a Rust
extension.

```bash
# Python 3.15+ — zero-install stdlib sampling profiler (Tachyon)
python -m profiling.sampling run src/myapp/cli.py
python -m profiling.sampling attach 12345

# Local — line-level cost breakdown, CPU + memory (pin uvx tool version per UVP-041)
uvx scalene@1.5.55 src/myapp/cli.py

# Local / production — attach to a running process by PID
sudo uvx py-spy@0.4.0 top --pid 12345
sudo uvx py-spy@0.4.0 record --pid 12345 -o profile.svg --duration 30
```

**Why.** Two failure modes from skipping the profile step:

1. **You optimize the wrong thing.** A developer "knows" the bottleneck is `parse_record()` because it's called in a loop and feels heavy. After two days porting it to Cython, total runtime drops by 2% — because the actual bottleneck was a synchronous `requests.get` at startup that nobody noticed. Profilers consistently catch this; intuition consistently doesn't.
2. **You take on permanent maintenance cost for marginal wins.** A Rust extension is real ongoing complexity: cross-platform wheels, ABI compatibility, build-time toolchain. If the profile shows the hot path is genuinely CPU-bound pure Python, that cost is paid for a real reason. If the profile shows the hot path is I/O-bound or already running in a C extension under the hood (numpy, pandas), the native extension would buy nothing.

What each profiler is for:

- **scalene** — line-by-line Python *and* native-time attribution, plus memory profiling. The native-time column is the differentiator: it tells you which lines are spent in pure Python vs. in C extensions, so you can tell whether the slow part is even something you *could* speed up by rewriting Python.
- **py-spy** — sampling profiler that attaches to a running process via `ptrace`/equivalent. ~1-2% overhead. Useful for "the prod service is slow right now, what is it doing?" — no instrumentation, no restart, no code changes.
- **`profiling.sampling` (Tachyon, PEP 799)** — on Python 3.15+, the stdlib ships its own sampling profiler: `python -m profiling.sampling run script.py`, or `python -m profiling.sampling attach <PID>` for a live process. The docs describe virtually zero overhead and sampling rates up to 1,000,000 Hz. A no-install option on 3.15+; scalene and py-spy still work on every version.

For pure-Python hot paths that the profile genuinely points at,
[`mypyc`](https://mypyc.readthedocs.io/) is the lowest-effort
step up: it compiles type-annotated Python to a C extension, with
no source changes required if your annotations are accurate. Cython
and Rust (via PyO3) are heavier options reserved for the cases
where mypyc can't represent the code (heavy use of dynamic
features, numpy interop where you want SIMD intrinsics).

**Caveat — py-spy and Python 3.12+.** py-spy has had a handful of
reliability and accuracy regressions on 3.12+ tracked in its issue
list — symbol-table changes upstream invalidated some assumptions
the profiler made. Check the
[py-spy issue tracker](https://github.com/benfred/py-spy/issues)
before depending on it for a critical investigation on the
newest Python.

**How.**

```bash
# Python 3.15+ — stdlib sampling profiler (zero extra dependency)
python -m profiling.sampling run src/myapp/main.py
python -m profiling.sampling attach "$(pgrep -f myapp)"

# Quick CPU+memory profile of a script (pin version per UVP-041)
uvx scalene@1.5.55 path/to/script.py

# Profile a specific function with reduced output
uvx scalene@1.5.55 --only-functions hot_module.expensive_call \
            --cpu-percent-threshold 1 \
            src/myapp/main.py

# Attach to a running process — sample for 30s, write a flamegraph
sudo uvx py-spy@0.4.0 record --pid "$(pgrep -f myapp)" -o flamegraph.svg -d 30

# Live top-style view of a running process
sudo uvx py-spy@0.4.0 top --pid "$(pgrep -f myapp)"
```

Workflow:

1. Reproduce the slow path with a representative workload.
2. Run `profiling.sampling` (3.15+), `scalene` (locally), or `py-spy record` (against a representative process).
3. Read the top entries by inclusive CPU time. Cross-reference with native-time column (scalene): if the time is in `numpy.sum`, you're not going to speed that up by rewriting `numpy`.
4. *Then* pick the optimization. Often it's "stop calling this in a loop," "cache the result," or "move it to a `ProcessPoolExecutor`" (PY-040). Native rewrites are the last resort.

**When NOT to apply.** Three cases:

1. **The workload is provably I/O-bound.** Profile shows >80% time in `select`/`epoll`/socket reads. No amount of mypyc speeds that up; address with async (PY-040) or batching.
2. **There's no actual performance complaint.** Don't profile for hypothetical wins; profile when something is observably too slow.
3. **You're optimizing a hot path that's already in a C extension.** numpy, pandas, lxml — the Python wrapper around them is typically microseconds. Rewriting that wrapper buys nothing.
