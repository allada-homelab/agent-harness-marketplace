---
name: python-best-practices
description: Use when working with Python projects — `.py` files, `pyproject.toml` (non-`[tool.uv]` sections), `ruff.toml`, `.ruff.toml`, `pytest.toml`, `conftest.py`, `mypy.ini`, `pyrightconfig.json`, `.python-version` — or when asked about Python layout, typing, linting, testing, async, logging, packaging, auditing, or profiling. Mentions of pytest, pytest-asyncio, anyio, mypy, pyright, basedpyright, pyrefly, ty, ruff, structlog, hatch, uv_build, or setuptools-scm are triggers. Covers PY- rules; use uv-best-practices for uv (`UVP-`) and containers-best-practices for Docker (`UV-`).
user-invocable: false
---

# Python best practices

A curated rule set for modern Python (3.11+) project work.

## Start here — read `./references/`, not just the rule index

**The rule index below is a map, not the full guidance.** Before applying or
flagging a rule, open its matching file under `./references/` and read the full
**What / Why / How / When NOT to apply** entry — never guess flags, pyproject
tables, checker overrides, or edge cases from a one-line summary. Cite the rule
ID when explaining a change (e.g., "`pyproject.toml` is the source of truth —
PY-002").

Adjacent skills:

- **uv as a Python project tool** (`[tool.uv]`, lockfile, workspaces, CI, migration) — see [`uv-best-practices`](../uv-best-practices/SKILL.md) (`UVP-*`).
- **Python in containers** (multi-stage builds, cache mounts, system-Python installs) — see [`containers-best-practices`](../containers-best-practices/SKILL.md) (`UV-*`).
- **FastAPI & database patterns** — see [`fastapi-best-practices`](../fastapi-best-practices/SKILL.md) and [`databases-best-practices`](../databases-best-practices/SKILL.md).

## When to apply this skill

Activate when any of these are true:

- Editing or generating `.py` files, `pyproject.toml` (non-`[tool.uv]` sections), `ruff.toml`, `.ruff.toml`, `pytest.toml`, `conftest.py`, `mypy.ini`, `pyrightconfig.json`, or `.python-version`.
- Reviewing a PR touching Python code, or advising on project structure, typing, linting, testing, async/concurrency, logging, packaging, security, or profiling.
- Mentioning `pytest`, `pytest-asyncio`, `anyio`, `hypothesis`, `mypy`, `pyright`, `basedpyright`, `pyrefly`, `ty`, `ruff`, `structlog`, `hatch`, `uv_build`, or `setuptools-scm`.

## Coverage

- **Project layout** (`project-layout.md`) — `src/` layout, `pyproject.toml` single source of truth, `[project]` metadata, `[build-system]` choice, `__init__.py` discipline.
- **Typing & static analysis** (`typing.md`) — pyright / basedpyright / mypy / pyrefly / ty, strict mode, `Protocol` vs `ABC`, `@override`, `TypedDict` vs `@dataclass(slots=True, kw_only=True)` vs Pydantic, PEP 604/585/673/695/728/742/747/750/814, `frozendict`, template strings (`t"..."`), deferred annotations (PEP 649/749), `LiteralString`, `sentinel`, `StrEnum`.
- **Linting & formatting** (`linting.md`) — ruff replacing black + isort + flake8 + pyupgrade, curated `select`, per-file ignores, nested `extend`, `--force-exclude`, no unattended unsafe fixes, `RUF100`, range suppression, `B012`.
- **Testing** (`testing.md`) — pytest 9.x+, `[tool.pytest]`, `--import-mode=importlib`, `filterwarnings`, `parametrize`, `pytest.approx`, fixture scoping, `tmp_path`, `conftest.py`/`pytest_plugins`, `pytest-asyncio` vs `anyio`, `pytest-randomly`, `pytest-xdist`, `hypothesis`, coverage gates, ruff `PT`.
- **Async & concurrency** (`async.md`) — `TaskGroup` + `except*`, bounded fan-out (`Semaphore`/`CapacityLimiter`), outbound HTTP timeouts + shared `httpx.AsyncClient`, `asyncio.timeout`, `create_task` GC trap, blocking-I/O detection, thread-safe loop entry, `anyio` for libraries, `InterpreterPoolExecutor`, `loop_factory`, free-threaded Python audit, `python -m asyncio ps`.
- **Logging** (`logging.md`) — module loggers, lazy `%` args, `stacklevel`, `NullHandler` for libraries, `dictConfig`, single handler attachment, `logger.exception`, `contextvars` + redaction, JSON to stdout + `structlog`, `QueueHandler`/`QueueListener`.
- **Packaging, security & profiling** (`packaging.md`) — PEP 639 SPDX `license`, `hatch-vcs`/`setuptools-scm`, Trusted Publishing (OIDC) + PEP 740 attestations, `py.typed`, TestPyPI, `[dependency-groups]` (PEP 735), `@warnings.deprecated`, PEP 723 scripts, aware UTC datetimes, `pip-audit`/`uv audit`, hash pinning, UTF-8 text I/O & safe `subprocess.run`, `profiling.sampling`/`scalene`/`py-spy`, `lazy import` (PEP 810).

## Applicability

Rules with no `when:` tag apply to every Python project. Run each check once,
then read the untagged rules plus the rules whose tag matched. `packaged` and
`publish` match the same checks as `uv-best-practices`.

| Tag | Applies when | Detect |
|---|---|---|
| `asyncio` | The code uses asyncio | `git grep -lE '^[[:space:]]*(import asyncio\|from asyncio\b)\|async def ' -- '*.py'` |
| `ruff` | ruff is configured or run | `git ls-files \| grep -E '(^\|/)\.?ruff\.toml$'`; or `git grep -lE '^\[tool\.ruff\|ruff-pre-commit\|\bruff (check\|format)' -- '*pyproject.toml' '.pre-commit-config.yaml' '.github/**'` |
| `pytest` | The test suite uses pytest | `git ls-files \| grep -E '(^\|/)(conftest\.py\|pytest\.ini\|\.?pytest\.toml\|tests?/test_[^/]*\.py)$'`; or `git grep -lE '^\[tool\.pytest\|import pytest' -- '*pyproject.toml' '*.py'` |
| `logging-config` | The code configures logging | `git grep -lE 'logging\.(basicConfig\|config\.dictConfig\|config\.fileConfig)\|\b(dictConfig\|basicConfig)\(\|\.addHandler\(\|\.addFilter\(\|QueueHandler\|structlog\.configure' -- '*.py'` |
| `structlog` | The code uses structlog | `git grep -lE '^[[:space:]]*(import\|from)[[:space:]]+structlog' -- '*.py'` |
| `packaged` | The project declares a build backend | `git grep -lE '^\[build-system\]\|^(tool\.uv\.)?package[[:space:]]*=[[:space:]]*true' -- '*pyproject.toml'` |
| `publish` | The repo uploads distributions | `git grep -lE 'uv publish\|gh-action-pypi-publish\|twine upload\|flit publish\|hatch publish\|poetry publish\|pdm publish\|maturin publish\|publish-url' -- '.github/**' '.gitlab-ci.yml' 'scripts/**' 'Makefile' 'justfile' 'Taskfile.yml' '*pyproject.toml'` |

Rules were last checked on 2026-11-03 against CPython v3.15.2 (5e58eaa),
ruff 0.17.3 (ba65abf), pytest 9.2.0 (ae1d0ff), structlog 26.1.0 (8174a86),
python/typing main (1f8d6f8), and packaging.python.org main (44c9aac) via
`rules-sweep`, plus mypy 2.4.1, basedpyright 1.40.2, pyright 1.1.414,
pyrefly 1.0, ty, hatchling 1.33, and pytest-asyncio 1.5.0; audited and
extended on 2026-11-30.

## Rules — Project layout

See [`references/project-layout.md`](./references/project-layout.md).

- **PY-002** — `pyproject.toml` is the single source of truth: all metadata goes in `[project]`, dev tools in `[dependency-groups]`, with no `setup.cfg` or `MANIFEST.in` for metadata; keep a `setup.py` only for programmatic C extensions.
- **PY-003** — Required `[project]` metadata for publishing: `description`, `readme`, `requires-python`, `license` (SPDX) + `license-files`, `classifiers`, `urls`. _(when: publish)_
- **PY-004** — Always declare `[build-system]` so tools don't fall back to legacy setuptools. Pick deliberately: `hatchling>=1.27` or bounded `uv_build` (see `UVP-029`) for pure Python, `maturin` / `scikit-build-core` for native extensions, `setuptools>=77.0.3` if needed.
- **PY-110** — Use a `src/` layout with tests in a top-level `tests/`, so tests import the installed package rather than the unbuilt checkout on `sys.path`. _(when: packaged)_
- **PY-006** — `__init__.py`: explicit `__all__` for re-exports; no side effects, no I/O, no global mutation at import time.

## Rules — Typing & static analysis

See [`references/typing.md`](./references/typing.md).

- **PY-010** — Use modern 3.11+ syntax: `X | Y` (PEP 604), `list[str]` / `dict[str, int]` (PEP 585), `collections.abc.Callable`/`Sequence`, `Self` (PEP 673). No `Union`/`Optional`, `typing.List`, `typing.Text`; ruff `UP006`/`UP007`/`UP045`/`UP035`/`UP019` enforce it.
- **PY-011** — Default to `basedpyright` or `pyright` for new projects (run inside the project env via `uv run basedpyright`, never isolated `uvx`); stay on `mypy` 2.x for established codebases unless conformance gaps block you; evaluate `pyrefly` 1.0 or `ty` when mypy plugins aren't needed.
- **PY-012** — Configure strict mode in `pyproject.toml` (`[tool.mypy] strict = true`, `[tool.pyright] typeCheckingMode = "strict"`, or basedpyright `"recommended"` per PY-092).
- **PY-013** — `Protocol` for structural interfaces (duck typing with type safety); `abc.ABC` only when enforced inheritance is required.
- **PY-119** — Mark every overriding method with `@override` (PEP 698) so a renamed or removed base method becomes a type error; basedpyright `reportImplicitOverride` flags unmarked overrides. _(requires python>=3.12 or typing-extensions>=4.4)_
- **PY-120** — Type any-value parameters as `object`, not `Any`, and ignored-return callbacks as `Callable[..., object]`, not `Any` or `None`; comment every remaining `Any` (ruff `ANN401`).
- **PY-121** — Take abstract, covariant parameter types (`Iterable`, `Sequence`, `Mapping`, `io.Reader`/`io.Writer`) and return concrete ones; an invariant `list[float]` parameter rejects `list[int]` and tuples.
- **PY-014** — Use `if TYPE_CHECKING:` for type-only imports + `from __future__ import annotations` on Python <3.14 for forward refs (on 3.14+ deferred evaluation is default — see PY-080).
- **PY-015** — `TypedDict` for JSON / API shapes (no runtime cost); `@dataclass` for internal records (see PY-125); `pydantic.BaseModel` only at system boundaries needing runtime validation.
- **PY-125** — Default dataclasses to `@dataclass(slots=True, kw_only=True)` (plus `frozen=True` for value objects) to save memory, reject typo'd attributes, and keep field evolution safe.
- **PY-016** — `# type: ignore[code]` and `# noqa: CODE` always with the explicit code — never bare. Bare ignores swallow future errors silently.
- **PY-069** — Prefer `TypeIs` (PEP 742) over `TypeGuard` for narrowing predicates — it narrows both branches so `assert_never` works. The narrowed type must be consistent with the parameter, and the unchecked body must be tested. _(requires python>=3.13 or typing-extensions>=4.10)_
- **PY-118** — End `match`/`if` chains over enums, `Literal`s and unions with `assert_never(x)`, and enable pyright `reportMatchNotExhaustive` or mypy `exhaustive-match`, so a new member is a type error. _(requires python>=3.11 or typing-extensions>=4.1)_
- **PY-071** — Use PEP 695 inline generic syntax (`def foo[T]`, `class Foo[T]`, `type Alias = ...`) on Python 3.12+. Variance is inferred; ruff `UP040`/`UP046`/`UP047` flag legacy forms; PEP 696 defaults require 3.13. _(requires python>=3.12)_
- **PY-117** — Type forwarding decorators with `ParamSpec` (`Callable[P, R] -> Callable[P, R]`, wrapper `*args: P.args, **kwargs: P.kwargs`, `Concatenate` for added parameters) so the wrapped signature survives.
- **PY-080** — On Python 3.14+, drop `from __future__ import annotations` — deferred annotation evaluation (PEP 649/749) is the default. _(requires python>=3.14)_
- **PY-081** — Use `TypedDict(closed=True)` / `extra_items=` for strict JSON shapes (PEP 728, Python 3.15+). _(requires python>=3.15 or typing-extensions>=4.13)_
- **PY-082** — Use `TypeForm[T]` (PEP 747) for functions that accept a type expression at runtime, instead of `type[T]` or `Any`. _(requires python>=3.15 or typing-extensions>=4.13)_
- **PY-092** — On basedpyright, start from `typeCheckingMode = "recommended"` (or `"all"`), not `"strict"` — strict leaves every basedpyright-only rule off; downgrade per rule for untyped deps.
- **PY-093** — Under basedpyright, suppress with `# pyright: ignore[rule]`; pyright ignores the code in `# type: ignore[code]`, so it silences the whole line.
- **PY-122** — Type your own SQL and shell-command sinks as `LiteralString` (PEP 675) with values passed separately, so pyright/basedpyright reject strings built from runtime input. _(requires python>=3.11 or typing-extensions>=4.1)_
- **PY-098** — Use `sentinel("NAME")` (PEP 661) instead of `_MISSING = object()` — readable repr, survives copy/pickle, narrows in type checkers. _(requires python>=3.15 or typing-extensions>=4.16)_
- **PY-124** — Use `enum.StrEnum` instead of `class C(str, Enum)`: the mixin's `str()` and f-string give `C.X`, not the value, on 3.11+; migrating changes that output (ruff `UP042`).
- **PY-126** — Use builtin `frozendict` (PEP 814) for immutable, hashable mappings and shared defaults instead of mutable module-level dicts or unhashable `MappingProxyType`. _(requires python>=3.15)_
- **PY-127** — Prefer PEP 750 template strings (`t"..."`) over f-strings for SQL, HTML, and shell libraries that accept `string.templatelib.Template`. _(requires python>=3.14)_

## Rules — Linting & formatting

See [`references/linting.md`](./references/linting.md).

- **PY-020** — Use `ruff` for both linting and formatting; drop `black`, `isort`, `flake8`, `pyupgrade`. Keep `mypy` / `pyright` (ruff isn't a type checker).
- **PY-021** — Recommended ruff rule selection: `E, W, F, B, I, UP, S, SIM, RUF` (an explicit `select` replaces ruff's default set). Declare `requires-python` so ruff infers `target-version`; set it explicitly under `--config ruff.toml` or when no `requires-python` exists. _(when: ruff)_
- **PY-022** — Per-file ignores for tests (`S101` asserts OK) and `__init__.py` (`F401` re-exports OK) via `[tool.ruff.lint.per-file-ignores]`; never ignore `F401`/`F811` in `conftest.py` (use `pytest_plugins` per PY-116). _(when: ruff)_
- **PY-102** — One ruff config per scope: ruff never merges configs (closest wins), so every nested `[tool.ruff]` / `ruff.toml` / `.ruff.toml` sets `extend` to the root config. _(when: ruff)_
- **PY-023** — Line length: 88 (ruff/black default). Don't fight the default unless your team already has a different standard.
- **PY-024** — pre-commit hook order: `ruff` (with `--fix` and `--force-exclude`) **before** `ruff-format`; align local vs remote hooks with `REPO-001`. _(when: ruff)_
- **PY-103** — Pass `--force-exclude` (or set `force-exclude = true`) when a local hook or script hands ruff explicit file paths; otherwise excluded generated/vendored files get linted and reformatted. _(when: ruff)_
- **PY-104** — Never apply ruff's unsafe fixes unattended: no `unsafe-fixes = true`, no `--unsafe-fixes` in hooks or CI; review with `--unsafe-fixes --diff` by hand. _(when: ruff)_
- **PY-025** — Enable `RUF100` to flag unused `noqa` directives so suppression comments don't accumulate as dead weight. _(when: ruff)_
- **PY-088** — Use ruff range suppression (`# ruff: disable[CODE]` / `# ruff: enable[CODE]`, ≥0.15) for multi-line blocks; always name the code and close every disable with a matching enable (`RUF104`). _(when: ruff)_ _(requires ruff>=0.15)_
- **PY-091** — Never `return` / `break` / `continue` out of a `finally` block (ruff `B012`; PEP 765 makes it a `SyntaxWarning` on 3.14).
- **PY-094** — Curate one explicit ruff `select` list (measure each family with `--statistics` first; prefer `select` over `extend-select`); never `ALL` or `preview = true` in long-lived projects. If one preview rule is needed, scope preview to `[tool.ruff.lint]` and set `explicit-preview-rules`. _(when: ruff)_

## Rules — Testing (pytest 9.x+)

See [`references/testing.md`](./references/testing.md).

- **PY-030** — pytest config in `pyproject.toml [tool.pytest]` (native TOML list `addopts` on pytest 9+; `[tool.pytest.ini_options]` on 8.x), never `setup.cfg`. Set `markers`, `testpaths`, and strict flags (`strict_config`, `strict_markers`, `strict_parametrization_ids`, `strict_xfail`); never globally suppress `PytestUnraisableExceptionWarning`. _(when: pytest)_
- **PY-111** — Set `addopts = ["--import-mode=importlib"]` so tests import the installed package, not the checkout via `sys.path`, and test basenames need not be unique; shared helpers go in the package, fixtures in `conftest.py`. _(when: pytest)_
- **PY-112** — `filterwarnings` lists `"error"` first and narrow ignores after (the last matching entry wins); never `--disable-warnings`. On pytest 9.1+, ratchet with `max_warnings` until `"error"` is feasible. _(when: pytest)_
- **PY-031** — Always `@pytest.mark.parametrize` over for-loops in test bodies — separate test IDs, every case runs, individually runnable. Values are passed without copying, so never mutate them in the test. _(when: pytest)_
- **PY-113** — Compare computed floats with `pytest.approx` (or `math.isclose`), never `==`. _(when: pytest)_
- **PY-032** — Default fixtures to `function` scope; escalate to `session` only for genuinely expensive resources. Use `yield` for teardown, with one state-changing action per fixture; `usefixtures` on a fixture is an error. _(when: pytest)_
- **PY-114** — Patch the name the code under test looks up (`mymodule.getcwd`), not the stdlib original; never patch builtins such as `open`; for code you own, pass the dependency in. _(when: pytest)_
- **PY-115** — Use `tmp_path` / `tmp_path_factory`, not the legacy `tmpdir` / `tmpdir_factory`; add `-p no:legacypath` to `addopts` so stray uses fail. _(when: pytest)_
- **PY-116** — Share fixtures via `conftest.py` or `pytest_plugins` in the top-level `conftest.py`; never import a fixture into a test module (unsupported, and ruff's F401 fix deletes the import). _(when: pytest)_
- **PY-033** — Register every custom marker in `[tool.pytest]` / `[tool.pytest.ini_options]`. Make every xfail strict with `strict_xfail = true` (`xfail_strict` before pytest 9), and pass `raises=` so unrelated failures are not hidden as XFAIL. _(when: pytest)_
- **PY-034** — Async tests: pick `pytest-asyncio` (`>=1.0`, dev deps in `[dependency-groups]`) *or* `anyio` and configure one. Don't mix. Default mode is `strict`; the old `event_loop` fixture is removed in 1.x. _(when: pytest)_
- **PY-035** — Coverage gate in `pyproject.toml [tool.coverage.report] fail_under = N` with `branch = true`. Treat 80% as a starting heuristic, not a magic number.
- **PY-074** — Add `pytest-randomly` (in `[dependency-groups]`) to shuffle test order per run and detect order-dependent tests; pairs with function-scope fixtures (PY-032). _(when: pytest)_
- **PY-086** — Enable ruff's `PT` family to mechanically enforce pytest style (`pytest.raises` on a broad exception without `match=`, wrong `parametrize` shapes, unittest-style asserts); don't list the removed PT004/PT005 in `ignore`. _(when: pytest)_
- **PY-087** — Add `pytest-xdist` (`-n auto`) for parallel runs once the suite passes reliably under random order. _(when: pytest)_
- **PY-130** — Use `hypothesis` property-based tests for parsers, serializers, round-trips, and stateful invariants, with a deterministic CI profile. _(when: pytest)_

## Rules — Async & concurrency (modern Python 3.11+)

See [`references/async.md`](./references/async.md).

- **PY-040** — `asyncio` for I/O-bound concurrency only; CPU-bound work goes to `ProcessPoolExecutor` or `concurrent.futures.InterpreterPoolExecutor` (PY-083) managed inside app lifespan, not at import time. _(when: asyncio)_
- **PY-041** — Never call blocking I/O inside async (`requests`, `time.sleep`, sync DB drivers — see `FAPI-040`/`FAPI-070`); in dev, enable debug mode (`PYTHONASYNCIODEBUG=1` / `python -X dev`) with the `asyncio` logger at `DEBUG` to catch slow callbacks. _(when: asyncio)_
- **PY-101** — Code in another OS thread enters the event loop only through `loop.call_soon_threadsafe` and `asyncio.run_coroutine_threadsafe(coro, loop)`, never through `call_soon`/`create_task` or a direct call on an asyncio `Queue`/`Event`/`Future`. _(when: asyncio)_
- **PY-042** — Call `asyncio.run()` once, at the top level; never nest it. Use `asyncio.Runner` for several top-level calls sharing one loop, and `asyncio.get_running_loop()` (PY-084) inside coroutines. _(when: asyncio)_
- **PY-043** — Prefer `asyncio.TaskGroup` (3.11+) over `asyncio.gather`, which does not cancel siblings on failure; bound fan-out with a semaphore (PY-128) and re-raise `CancelledError`. _(when: asyncio)_
- **PY-128** — Bound async fan-out with `asyncio.Semaphore` (or `anyio.CapacityLimiter`) instead of launching unbounded tasks over dynamic collections. _(when: asyncio)_
- **PY-129** — Always set explicit timeouts on outbound HTTP/network calls and reuse a pooled `httpx.AsyncClient` / `Client` across requests.
- **PY-044** — Wrap async generators in `contextlib.aclosing()` when iteration may break early — don't rely on GC to call `aclose()`. _(when: asyncio)_
- **PY-045** — Library code that must work on asyncio *and* Trio uses `anyio`; applications that own their runtime use `asyncio` directly. _(when: asyncio)_
- **PY-067** — Keep a strong reference (`set[asyncio.Task[object]]`) to fire-and-forget `asyncio.create_task` and `asyncio.shield()` tasks, retrieving exceptions in the done-callback; prefer `TaskGroup` or durable queues (`FAPI-043`). _(when: asyncio)_
- **PY-099** — Await or schedule every coroutine call; a bare `f()` creates a coroutine that never runs and only warns `coroutine ... was never awaited`. Type checkers flag it (`reportUnusedCoroutine`, mypy `unused-coroutine`). _(when: asyncio)_
- **PY-068** — Prefer `async with asyncio.timeout(N):` (3.11+) for block-level timeouts (`wait_for` uses it internally since 3.12) and catch `TimeoutError` outside the block. `asyncio.wait(timeout=)` and `as_completed(timeout=)` leave unfinished tasks running, so cancel them yourself. _(when: asyncio)_
- **PY-079** — Audit `sys._is_gil_enabled()` across your full dependency graph before adopting free-threaded Python (PEP 703 / 779, stable ABI on 3.15+) in production.
- **PY-083** — On Python 3.14+, use `concurrent.futures.InterpreterPoolExecutor` for CPU-bound work needing process-like isolation at thread-like cost. _(requires python>=3.14)_
- **PY-084** — Use `asyncio.get_running_loop()`, never `asyncio.get_event_loop()` — the latter raises `RuntimeError` on 3.14+ with no running loop. _(when: asyncio)_
- **PY-100** — Configure the event loop with `asyncio.run(..., loop_factory=...)` / `asyncio.Runner(loop_factory=...)`, not `set_event_loop_policy`, a policy subclass or `uvloop.install()`; the policy system is deprecated and slated for removal in 3.16. _(when: asyncio)_ _(requires python>=3.12)_
- **PY-085** — Introspect stuck async apps with `python -m asyncio ps <pid>` / `pstree <pid>` (3.14+) instead of adding instrumentation. _(when: asyncio)_ _(requires python>=3.14)_
- **PY-123** — Catch `TaskGroup` failures with `except*` (`except ValueError:` never matches the wrapping `ExceptionGroup`, even for one failed task); no `return`/`break`/`continue` inside `except*`, and one `try` can't mix `except` and `except*`. _(when: asyncio)_

## Rules — Logging

See [`references/logging.md`](./references/logging.md).

- **PY-050** — Module-level `logger = logging.getLogger(__name__)` at the top of every file. Never call `logging.info(...)` (root logger) directly: with no root handlers it runs `basicConfig()` for you, so the entry point's own `basicConfig` becomes a no-op. Ruff `LOG015` flags it.
- **PY-051** — Pass positional args to log methods (`logger.info("user %s", user_id)`); never f-strings, `.format()`, `%` or `+` (ruff `G004`/`G001`-`G003`). Defers the formatting (argument expressions still run, so guard expensive ones with `isEnabledFor`); preserves Sentry / aggregator grouping.
- **PY-106** — A helper that logs on its caller's behalf passes `stacklevel=2` (+1 per extra layer) so records report the caller's file, line and function, not the helper's.
- **PY-052** — Libraries add only `logging.NullHandler()` and configure nothing else. Never call `basicConfig`, never set levels, never add handlers in library code. _(when: packaged)_
- **PY-053** — Applications configure via `logging.config.dictConfig(...)` with `disable_existing_loggers: False`. Never use `basicConfig` outside one-off scripts: it is root-only and does nothing once root has handlers unless `force=True`. _(when: logging-config)_
- **PY-105** — Attach handlers once, on the root (or one top-level) logger, and let children propagate; a handler on a propagating child plus one on an ancestor emits every record twice. _(when: logging-config)_
- **PY-054** — `logger.exception("msg")` inside `except` blocks; outside `except`, pass the exception object: `logger.error("msg", exc_info=exc)`. `exception()` or `exc_info=True` outside `except` logs `NoneType: None`. Ruff `LOG004` / `LOG014` enforce it.
- **PY-055** — Propagate context (`request_id`, `user_id`) via `contextvars` + a `logging.Filter` (or `structlog.contextvars`; avoid Starlette `BaseHTTPMiddleware`, `OBS-006`). Redact secrets at the formatter/filter, not call sites. _(when: logging-config)_
- **PY-056** — Production: JSON to stdout, no in-process rotation — let the container/systemd handle log capture and rotation. Application code uses `structlog` (`WriteLoggerFactory` or stdlib `ProcessorFormatter` with `QueueHandler`, `dict_tracebacks` before the renderer, no deprecated `AsyncBoundLogger`); library code uses stdlib `logging`. _(when: logging-config)_
- **PY-076** — Wrap downstream handlers in `QueueHandler` / `QueueListener` (with `atexit.register(listener.stop)` pre-3.12) so log I/O happens off the request thread / event loop. 3.12+ resolves handlers by name in `dictConfig`. _(when: logging-config)_

## Rules — Packaging & PyPI publishing

See [`references/packaging.md`](./references/packaging.md).

- **PY-060** — `license` is an SPDX string (PEP 639): `license = "MIT"`, with explicit `license-files`, no `License ::` classifiers, and a PEP 639-capable backend floor in `[build-system] requires`. The `{text = "MIT"}` / `{file = "LICENSE"}` table forms are deprecated. _(when: packaged)_ _(requires hatchling>=1.27 or setuptools>=77.0.3 or flit-core>=3.12 or pdm-backend>=2.4 or poetry-core>=2.2 or uv-build>=0.7.19)_
- **PY-061** — Derive version from git tags via `hatch-vcs` (hatchling>=1.27) or `setuptools-scm` (setuptools>=77.0.3) and list it in `dynamic = ["version"]`; read other distributions' versions with `importlib.metadata.version()`. _(when: packaged)_
- **PY-062** — Publish from CI via **Trusted Publishing (OIDC)** with PEP 740 attestations (on by default in `pypa/gh-action-pypi-publish` v1.11.0+; never set `attestations: false`), not API tokens: isolate `uv build --no-sources` from the publish job (`id-token: write`, pinned actions/runner, `persist-credentials: false`, `enable-cache: false`). _(when: publish)_
- **PY-063** — Build with `uv build` or `python -m build` — both produce sdist + wheel together. Verify with `twine check dist/*` before upload; a `.md`/`.rst` readme sets its content type, other suffixes need `content-type`. _(when: packaged)_
- **PY-107** — Typed libraries ship an empty `py.typed` marker inside the import package (beside `__init__.py`) and confirm the wheel contains it — without it type checkers treat the package as untyped. _(when: packaged)_
- **PY-064** — Upload to TestPyPI once per release or release candidate (via named `[[tool.uv.index]]` + `uv publish --index testpypi`, `UVP-087`, or `gh-action-pypi-publish`) to catch metadata/README issues before PyPI. _(when: publish)_
- **PY-065** — Dev, test and docs tools go in `[dependency-groups]` (PEP 735; `pip install --group` on pip 25.1+, `uv sync`), never `[project.dependencies]`; `[project.optional-dependencies]` is only for optional runtime features consumers install as extras.
- **PY-109** — Build aggregate extras by self-reference (`all = ["your-project[gui,cli]"]`) instead of copying each extra's dependencies. _(when: packaged)_
- **PY-066** — Use `warnings.warn(..., DeprecationWarning, stacklevel=2)` for conditional/argument-level deprecations; use `@warnings.deprecated` (PY-070) for whole functions and classes.
- **PY-070** — `@warnings.deprecated` (PEP 702, 3.13+ / `typing_extensions`) for type-checker-visible deprecations — flags call sites inline at edit time, not just at runtime. _(requires python>=3.13 or typing-extensions>=4.5)_
- **PY-072** — Use PEP 723 inline script metadata (`# /// script` block) for standalone scripts with deps; see `UVP-024` for `uv run --script` and lock workflows.
- **PY-108** — Never work around `externally-managed-environment` with `--break-system-packages` / `PIP_BREAK_SYSTEM_PACKAGES=1`; create a virtual environment instead.
- **PY-073** — `datetime.now(UTC)` / always-aware datetimes; `datetime.utcnow()` and `datetime.utcfromtimestamp()` are deprecated as of 3.12. Pair with ruff `DTZ` (opt-in per PY-021).

## Rules — Security

See [`references/packaging.md`](./references/packaging.md) (security-adjacent
rules live alongside packaging because that's where the CI pipeline owns
them).

- **PY-077** — Audit dependencies for known CVEs in CI with `pip-audit` (PyPA, OSV-backed) or `uv audit` (`UVP-028`). Don't gate releases on it silently — fail the build.
- **PY-090** — Pin dependency hashes (`uv lock`, or `--generate-hashes` for pip) and verify them with `uv sync --locked` / `--require-hashes` in CI to blunt substitution attacks.
- **PY-131** — Pass `encoding="utf-8"` explicitly on text I/O when supporting Python <3.15 (`PLW1514`), and pass `check=True, timeout=...` (never `shell=True` with untrusted input) to `subprocess.run`.

## Rules — Profiling & performance

See [`references/packaging.md`](./references/packaging.md).

- **PY-078** — Profile with `profiling.sampling` (Python 3.15+ stdlib Tachyon), `scalene` (local CPU + memory + native time), or `py-spy` (live sampling, pinned `uvx`) *before* reaching for `mypyc`, Cython, or Rust extensions.
- **PY-095** — Use `lazy import` / `lazy from ... import` (PEP 810) for heavy modules most runs don't use; module scope only, never around side-effect imports. _(requires python>=3.15)_
