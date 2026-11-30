---
type: Best-Practice Rule
title: Generate typed clients from a committed OpenAPI schema; fail CI when it drifts
description: Generate typed clients from a committed `openapi.json` with stable operation IDs (`generate_unique_id_function`, guarding `if route.tags`); a test fails when the schema drifts.
tags: [ci, compatibility, schema]
x-bp-when: openapi-clients
---

**What.** Give operations stable IDs with `generate_unique_id_function`
(tag + function name), export `app.openapi()` to a committed
`openapi.json`, and generate clients from that file. For TypeScript,
FastAPI's docs use Hey API (`npx @hey-api/openapi-ts -i ./openapi.json -o
src/client`); OpenAPI Generator covers other languages. A test compares
the committed file with `app.openapi()`, so a route change cannot ship
without a regenerated schema.

**Why.** A hand-written client drifts from the server without any
signal: a renamed field or a new required parameter becomes a 422 in
production. A generated client makes it a build error. FastAPI's docs
say "if you build the client, it will error out if you have any
mismatch". By default FastAPI builds operation IDs from the function
name, path and method (`createItemItemsPost`), so moving a route renames
the generated method. A tag + name ID keeps the names stable. The
committed schema also makes every API change visible in review.

**How.**

```python
# app/main.py
from fastapi import FastAPI
from fastapi.routing import APIRoute


def unique_id(route: APIRoute) -> str:
    # Guard against untagged routes (e.g. /healthz, /readyz) so startup never raises IndexError.
    return f"{route.tags[0]}-{route.name}" if route.tags else route.name


app = FastAPI(generate_unique_id_function=unique_id)
```

```python
# tests/test_openapi.py
import json
import pathlib

from app.main import app


def test_openapi_schema_is_current() -> None:
    committed = json.loads(pathlib.Path("openapi.json").read_text())
    assert app.openapi() == committed, "schema drifted: regenerate openapi.json and the clients"
```

```bash
python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=2))" > openapi.json
npx @hey-api/openapi-ts -i ./openapi.json -o src/client
```

**When NOT to apply.** An API with no typed-language clients, or whose
only client is Python code in the same repo that imports the Pydantic
models directly. FastAPI emits OpenAPI 3.1, so the generator must
support 3.1.
