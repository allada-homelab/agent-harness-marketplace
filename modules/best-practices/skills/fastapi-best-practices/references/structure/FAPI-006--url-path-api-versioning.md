---
type: Best-Practice Rule
title: Version the API by URL path prefix (`/v1`), not by header
description: Version the API by URL path prefix (`/v1`), not by header.
tags: [versioning, compatibility]
---

**What.** Expose major versions as `app.include_router(v1, prefix="/v1")` /
`app.include_router(v2, prefix="/v2")`. Avoid header-based major versioning
(`Accept-Version: 2`) in FastAPI-generated APIs.

**Why.** Header versioning is absent from default access logs,
unrepresentable in the OpenAPI `paths` object, untestable from a browser
address bar, and cached per version by a CDN only with explicit `Vary` or
cache-key configuration (Cloudflare and CloudFront ignore origin `Vary` by
default). Path versioning yields a clean
OpenAPI schema where each version is a distinct path group, and generated
clients can target a version by URL.

**How.**

```python
app.include_router(v1_router, prefix="/v1", tags=["v1"])
app.include_router(v2_router, prefix="/v2", tags=["v2"])
```

**When NOT to apply.** APIs with a strict hypermedia/content-negotiation
contract that already standardizes on media-type versioning
(`Accept: application/vnd.api.v2+json`), or a single-consumer internal
API where you roll forward in place and never run two versions at once.
Finer-grained versions *within* a path major version can ride a header or
query parameter: Google's interface-based versioning keeps `v1` in the
path and sends a date version in `X-Goog-Api-Version` or `$apiVersion`
(https://google.aip.dev/185).
