---
name: fastapi-best-practices
description: Use when building or reviewing FastAPI services — APIRouter layout, create_app() factories, lifespan/TypedDict state, Pydantic v2 models, PATCH exclude_unset, Query() models, UploadFile streaming, WebSockets, Depends()/Security() async vs sync, OAuth2/JWT/Argon2 auth, pydantic-settings, async SQLAlchemy/async_sessionmaker/Alembic, TestClient/httpx/LifespanManager tests, RFC 9457 problem+json errors, OpenAPI client generation, Uvicorn proxy/body-limit/graceful-shutdown deployment, CORS, OpenTelemetry, request-id middleware, and /healthz /readyz probes (`FAPI-*`, `OBS-*`, `API-*`). General Python rules live in python-best-practices; database rules in databases-best-practices.
user-invocable: false
---

# FastAPI best practices

A curated rule set for building production FastAPI services. This skill
is FastAPI-specific: language-level concerns live in
[`python-best-practices`](../python-best-practices/SKILL.md), SQL and
PostgreSQL/SQLite rules live in
[`databases-best-practices`](../databases-best-practices/SKILL.md), and
container packaging lives in
[`containers-best-practices`](../containers-best-practices/SKILL.md).

## Start here — read `./references/`, not just the rule index

The rule index below is a **map, not the full guidance** — one-line
summaries omit middleware ordering constraints, async/sync footguns,
version floors, and exceptions.

1. **Applying or auditing any rule:** Open the corresponding file under
   `./references/` (`structure.md`, `models-validation.md`,
   `settings.md`, `dependencies.md`, `path-operations.md`, `errors.md`,
   `security.md`, `async-db.md`, `testing.md`, `deployment.md`,
   `observability.md`) and read the full **What / Why / How / When NOT
   to apply** entry — never guess flags or exceptions from the summary.
2. **Scoped audits:** Run the `## Applicability` checks below once, then
   read all untagged rules plus every rule whose `when:` tag matched.
3. **Explaining changes:** Cite the stable rule ID (e.g., `FAPI-071`,
   `OBS-004`, `API-003`).

## When to apply this skill

Activate when any of these are true:

- A file imports `fastapi`, `APIRouter`, `Depends`, `pydantic`, or `uvicorn`, or you're editing a FastAPI app (`create_app`, `FastAPI(...)`, `routers/`, path-operation decorators, WebSockets).
- The user asks about FastAPI structure, dependencies, Pydantic v2 API schemas, `PATCH` handling, `UploadFile`, lifespan, OAuth2/JWT/Argon2 auth, async SQLAlchemy sessions, RFC 9457 error handling, testing, observability, or deploying FastAPI behind a proxy or in containers.
- The user references a `FAPI-`, `OBS-`, or `API-` rule ID.

## Coverage

Topics the rule index below covers, for matching against the task at hand:

- **Structure & lifecycle** — per-domain `APIRouter`s, router-level shared dependencies, `create_app(settings)` app factory, `lifespan` context manager, `app.state` vs Starlette 0.52+ typed `TypedDict` lifespan state, and `/v1` URL versioning.
- **Models & validation** — `ConfigDict`, separate input/output schemas, return-type annotations vs `response_model=`, sparse output `response_model_exclude_unset`, `PATCH` `model_dump(exclude_unset=True)` + `extra="forbid"`, `Query()`/`Header()`/`Cookie()` Pydantic models with bounded `limit`, and documenting custom `Response` media types.
- **Settings** — `pydantic-settings` `BaseSettings`, `@lru_cache` + `async def` injection + `_env_file=None`, `SecretStr`, and file-backed secrets ranking above env vars.
- **Dependencies** — `Annotated` aliases (and PEP 695 caveat), `try/finally` + rollback `yield` dependencies, `Depends(scope="function")` for streaming/early release, `Security(scopes=...)`, and keeping trivial dependencies `async def`.
- **Path operations** — `async def` vs `def` vs process/interpreter pools for CPU work, `status.HTTP_*`, bounded `limit + 1` cursor pagination, `BackgroundTasks` boundaries (no request DB session), chunked `UploadFile` streaming, WebSocket auth/`Origin`/`WebSocketDisconnect` hygiene, and committed `openapi.json` client generation.
- **Error handling** — unified RFC 9457 `application/problem+json` across `StarletteHTTPException`, `RequestValidationError` (redacting `"input"` + `HTTP_422_UNPROCESSABLE_CONTENT`), catch-all `Exception` 500s, and OpenAPI `responses=` declarations.
- **Security** — offloaded Argon2 via `pwdlib`, non-import-time dummy-hash verification, PyJWT `algorithms=` allow-list + `require` claims, `OAuth2PasswordBearer`, and constant-time `hmac.compare_digest` bearer checks.
- **Async database** — no sync `Session` in `async def`, per-process lifespan engine + `async_sessionmaker(expire_on_commit=False)`, `selectinload`/`lazy="raise"` against `MissingGreenlet`, and async Alembic migrations.
- **Testing** — `TestClient` vs `httpx.AsyncClient` + `ASGITransport` + `anyio_backend`, `try/finally` `dependency_overrides`, and `LifespanManager(app) as manager` (`manager.app`).
- **Deployment** — single Uvicorn process per container, `--proxy-headers` / `--forwarded-allow-ips` / `root_path`, CORS + 500 ordering, and request body size limits + `--timeout-graceful-shutdown`.
- **Observability** — `/healthz` liveness vs `/readyz` readiness, OTel API + endpoint-gated SDK/OTLP metrics, pure-ASGI `RequestIdMiddleware` writing both ContextVar and `scope["state"]`.

Rules were last checked and updated on 2026-11-30 against FastAPI 0.165+,
Starlette 0.52+, Pydantic v2 / pydantic-settings 2.15+, SQLAlchemy 2.0,
and Uvicorn.

## Applicability

Rules with no `when:` tag apply to every FastAPI service. A tagged rule
applies only when its tag's check matches the repository. To audit a
repo, run each check once, then read the untagged rules plus the rules
whose tag matched.

| Tag | Applies when | Detect |
|---|---|---|
| `sqlalchemy` | The app uses SQLAlchemy or Alembic | `git grep -lE 'sqlalchemy\|alembic' -- '*.py' '*pyproject.toml' 'alembic.ini'` |
| `auth` | The app handles passwords, JWTs, OAuth2, or bearer tokens | `git grep -lE 'OAuth2\|HTTPBearer\|pwdlib\|passlib\|pyjwt\|import jwt\|Security\(\|compare_digest' -- '*.py' '*pyproject.toml'` |
| `uploads` | The app accepts file uploads | `git grep -lE 'UploadFile\|\bFile\(' -- '*.py'` |
| `websockets` | The app exposes WebSocket endpoints | `git grep -lE '@[a-z_]+\.websocket\(\|WebSocket\b' -- '*.py'` |
| `otel` | The app configures OpenTelemetry | `git grep -lE 'opentelemetry\|OTEL_\|FASTAPI_OTEL_' -- '*.py' '*pyproject.toml' '*Dockerfile*' '*compose*.y*ml'` |
| `openapi-clients` | The repo commits an OpenAPI schema or generates clients | `git ls-files \| grep -E '(^\|/)openapi\.(json\|ya?ml)$' \|\| git grep -lE 'openapi-ts\|generate_unique_id_function\|app\.openapi\(' -- '*.py' 'package.json' Makefile justfile` |
| `deploy` | The repo configures Uvicorn, proxy headers, CORS, or containers | `git grep -lE 'uvicorn\|fastapi run\|CORSMiddleware\|root_path\|forwarded-allow-ips' -- '*.py' '*Dockerfile*' '*compose*.y*ml' Makefile justfile .github/workflows` |
| `tests` | The repo has a pytest test suite | `git ls-files \| grep -E '(^\|/)tests?/.*\.py$\|test_[^/]+\.py$'` |
| `secret-files` | The app reads mounted secret files | `git grep -lE 'secrets_dir\|file_secret_settings\|^[[:space:]]*secrets:' -- '*.py' '*compose*.y*ml'` |

## Rules — Structure & lifecycle

See [`references/structure.md`](./references/structure.md).

- **FAPI-001** — One `APIRouter` per domain, collected in `routers/`.
- **FAPI-002** — Declare shared auth/validation dependencies on the `APIRouter`, not per route.
- **FAPI-003** — Set `prefix`/`tags` at `include_router()` for routers reused across apps.
- **FAPI-004** — Use a `lifespan` context manager for startup/shutdown; never `@app.on_event`.
- **FAPI-005** — Share startup-created resources via `app.state`, not module-level globals.
- **FAPI-006** — Version the API by URL path prefix (`/v1`), not by header.
- **FAPI-094** — Type lifespan state: yield a `TypedDict` and read it through one `async def` dependency that casts to `Request[AppState]`; never annotate a route parameter as `Request[AppState]`. _(requires starlette>=0.52)_
- **FAPI-099** — Build the app in a `create_app(settings)` factory (run via `uvicorn --factory`), not at module import time, so tests can inject settings into `lifespan` cleanly.

## Rules — Models & validation

See [`references/models-validation.md`](./references/models-validation.md).

- **FAPI-010** — Configure Pydantic v2 models with `model_config = ConfigDict(...)`, not inner `class Config`.
- **FAPI-011** — Use separate input and output models so secrets never leak into responses.
- **FAPI-012** — Prefer a return-type annotation over `response_model=` when the shapes match.
- **FAPI-013** — Set `response_model_exclude_unset=True` for sparse/partial-record responses (not inbound `PATCH` — see `FAPI-102`).
- **FAPI-014** — Document custom `Response` media types with `response_class=` / `responses=`; only add `response_model=None` for mixed union returns (`Item | Response`).
- **FAPI-097** — Group 3+ query, header, or cookie parameters into Pydantic models (`Annotated[Params, Query()]`) and always bound collection `limit`. _(requires fastapi>=0.115)_
- **FAPI-102** — Use `payload.model_dump(exclude_unset=True)` for `PATCH` updates (preserving explicit `null`s) and `ConfigDict(extra="forbid")` on strict input schemas.

## Rules — Settings

See [`references/settings.md`](./references/settings.md).

- **FAPI-020** — Use `pydantic-settings` `BaseSettings` for config, not scattered `os.getenv` (pass `_env_file=None` in tests).
- **FAPI-021** — Cache `Settings()` in `@lru_cache` and inject via an `async def` dependency (or `create_app(settings)` for `lifespan`).
- **FAPI-022** — Type secret fields as `SecretStr`.
- **API-002** — Rank mounted secret files above environment variables via `settings_customise_sources`. _(when: secret-files)_

## Rules — Dependencies

See [`references/dependencies.md`](./references/dependencies.md).

- **FAPI-030** — Declare dependencies as `Annotated[T, Depends(fn)]` and reuse via `TypeAlias` / assignment aliases (mind the PEP 695 `type` alias caveat).
- **FAPI-031** — Wrap `yield` dependencies in `try/finally` (and `rollback()` on error for DB sessions) so cleanup runs on failure.
- **FAPI-032** — Use `Security(fn, scopes=[...])` (not `Depends`) for OAuth2 scope-bearing auth. _(when: auth)_
- **FAPI-095** — Use `Depends(fn, scope="function")` when a `yield` dependency must close before the response is sent (the default closes after it). _(requires fastapi>=0.121.1)_
- **FAPI-098** — Keep trivial, in-memory dependencies `async def`, not `def`, to avoid AnyIO threadpool dispatch overhead.

## Rules — Path operations

See [`references/path-operations.md`](./references/path-operations.md).

- **FAPI-040** — Use `async def` for async I/O; use `def` for blocking sync I/O / GIL-releasing C extensions, and offload pure-Python CPU-bound work to a process or interpreter pool (`PY-040`/`PY-083`).
- **FAPI-041** — Use `status.HTTP_*` constants and semantic codes (`201` create, `204` delete).
- **FAPI-042** — Use bounded `limit + 1` cursor (keyset) pagination for large collections; offset only for small bounded sets.
- **FAPI-043** — Use `BackgroundTasks` only for fire-and-forget work (never pass the request DB session into a background task); escalate durable jobs to a queue.
- **FAPI-101** — Stream `UploadFile` in chunks with explicit size and magic-byte checks; never unbounded `await file.read()` or untrusted `file.filename` paths. _(when: uploads)_
- **FAPI-103** — Authenticate WebSockets and validate `Origin` before `accept()`, handle `WebSocketDisconnect` cleanly, and don't rely on HTTP middleware. _(when: websockets)_
- **API-004** — Generate typed clients from a committed `openapi.json` with stable operation IDs (`generate_unique_id_function`, guarding `if route.tags`); a test fails when the schema drifts. _(when: openapi-clients)_

## Rules — Error handling

See [`references/errors.md`](./references/errors.md).

- **FAPI-050** — Register an RFC 9457 handler against `StarletteHTTPException` to also catch routing 404/405.
- **FAPI-051** — Override `RequestValidationError` with `status.HTTP_422_UNPROCESSABLE_CONTENT`, returning `problem+json` and omitting `exc.errors()` `"input"` so secrets/PII aren't reflected.
- **FAPI-052** — Register a catch-all `Exception` handler returning a uniform `500` `problem+json` body (reading `request.state.request_id`); don't log in it (the server already does).
- **API-003** — Return RFC 9457 `application/problem+json` bodies (`type`, `title`, `status`, string `detail`, structured extensions) uniformly across all HTTP API errors.
- **API-005** — Declare non-2xx responses with `responses={404: {"model": ProblemOut, "content": {"application/problem+json": ...}}}` so OpenAPI and generated clients see the error body. _(when: openapi-clients)_

## Rules — Security

See [`references/security.md`](./references/security.md).

- **FAPI-060** — Hash passwords with Argon2 via `pwdlib` and offload `.hash()` / `.verify()` off the event loop (`run_in_threadpool`); never plaintext, MD5, or SHA-1. _(when: auth)_
- **FAPI-061** — Verify against a lazy/pre-computed dummy hash (offloaded off the event loop, never hashed at import time) when the user lookup misses. _(when: auth)_
- **FAPI-062** — Never put secrets, PII, or session state in a JWT payload, and pass an explicit `algorithms=` allow-list + `require: ["exp", "sub"]` to `jwt.decode`. _(when: auth)_
- **FAPI-063** — Point `OAuth2PasswordBearer(tokenUrl=...)` at the real token endpoint path. _(when: auth)_
- **API-001** — Compare bearer tokens with `hmac.compare_digest` on bytes, never `==`. _(when: auth)_

## Rules — Async database

See [`references/async-db.md`](./references/async-db.md).

- **FAPI-070** — Never use a sync SQLAlchemy `Session` inside an `async def` route; inject an `AsyncSession` from a lifespan-owned `async_sessionmaker` and handle `None` as 404. _(when: sqlalchemy)_
- **FAPI-071** — Create one async engine and `async_sessionmaker` per process in `lifespan` (never per request), with per-replica pool sizing and driver timeouts (`PG-001`, `PG-014`, `PG-019`). _(when: sqlalchemy)_
- **FAPI-072** — Manage schema with async Alembic (`alembic init -t async`) in a pre-deploy step; don't call `create_all()` in production. _(when: sqlalchemy)_
- **FAPI-096** — Configure `async_sessionmaker(expire_on_commit=False)` and explicit eager loading (`selectinload`/`joinedload` + `lazy="raise"`) to prevent `MissingGreenlet` crashes. _(when: sqlalchemy)_

## Rules — Testing

See [`references/testing.md`](./references/testing.md).

- **FAPI-080** — Use `TestClient` for sync tests, `httpx.AsyncClient` + `ASGITransport` (with an `asyncio` `anyio_backend` fixture) for async; use `raise_server_exceptions=False` when testing 500 handlers. _(when: tests)_
- **FAPI-081** — Swap dependencies with `app.dependency_overrides` restored in `try/finally` (or via `create_app`), not monkeypatching. _(when: tests)_
- **FAPI-082** — Enter `TestClient(app)` as a context manager, or `async with LifespanManager(app) as manager:` passing `ASGITransport(app=manager.app)`, so `lifespan` and yielded state run in tests. _(when: tests)_

## Rules — Deployment

See [`references/deployment.md`](./references/deployment.md).

- **FAPI-090** — Run one Uvicorn process per container (directly from `.venv/bin`, never `uv run` as PID 1); let the orchestrator replicate. _(when: deploy)_
- **FAPI-091** — Behind a proxy, run `uvicorn` with `--proxy-headers` + `--forwarded-allow-ips` (or `FORWARDED_ALLOW_IPS` env with `fastapi run`) and set `root_path`. _(when: deploy)_
- **FAPI-092** — Never combine `allow_origins=["*"]` with `allow_credentials=True` in CORS, and remember `ServerErrorMiddleware` sits outside `CORSMiddleware` on 500s. _(when: deploy)_
- **FAPI-100** — Enforce request body size limits (proxy + ASGI middleware) and set `--timeout-graceful-shutdown` on Uvicorn below the container stop grace period. _(when: deploy)_

## Rules — Observability

See [`references/observability.md`](./references/observability.md).

- **OBS-001** — `/healthz` is liveness (no dependency checks); `/readyz` is readiness (checks the database, 503 problem+json).
- **OBS-003** — Always instrument against the OTel API (FastAPI 0.142+ does it natively); start the SDK/exporters only when `OTEL_EXPORTER_OTLP_ENDPOINT` is set. _(when: otel)_
- **OBS-004** — Reuse a safe `X-Request-ID` (else generate one), store it in both the ContextVar and `scope["state"]` (for 500 handlers), echo it via `MutableHeaders`, and stamp it on every log line with `trace_id`/`span_id`.
- **OBS-005** — Push HTTP metrics over OTLP on the stable `http.server.request.duration` (native on FastAPI 0.142+, else `OTEL_SEMCONV_STABILITY_OPT_IN=http`); `OTEL_METRICS_EXPORTER=none` turns them off. _(when: otel)_
- **OBS-006** — Use pure ASGI middleware, not `BaseHTTPMiddleware`, for anything that sets a ContextVar.
