---
type: Best-Practice Rule
title: Stream `UploadFile` in chunks with size and type checks; never unbounded `await file.read()` or untrusted `file.filename`
description: Stream `UploadFile` in chunks with explicit size and magic-byte checks; never unbounded `await file.read()` or untrusted `file.filename` paths.
tags: [input-validation, resource-limits, filesystem]
x-bp-when: uploads
---

**What.** Read `UploadFile` incrementally in fixed chunks
(`await file.read(64 * 1024)`), abort with `413 Content Too Large` the
moment total bytes exceed an explicit cap, verify content type from
file bytes/magic headers rather than trusting `file.content_type`, and
never use `file.filename` directly as a filesystem path.

**Why.** Two critical failure modes in naive upload handlers:

1. **Unbounded memory consumption.** Calling `await file.read()` with no
   chunk size loads the entire upload into RAM — a single large upload
   OOM-kills the worker (even if `SpooledTemporaryFile` spooled it to
   disk first).
2. **Path traversal and spoofed MIME types.** Both `file.filename` and
   `file.content_type` are client-supplied headers. Writing to
   `UPLOAD_DIR / file.filename` lets an attacker escape `UPLOAD_DIR`
   with `../../...` or overwrite existing files, and trusting
   `content_type == "image/png"` allows arbitrary payload uploads.

**How.**

```python
import uuid
from pathlib import Path

import aiofiles
from fastapi import HTTPException, UploadFile, status

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MiB
CHUNK_SIZE = 64 * 1024


@router.post("/uploads", status_code=status.HTTP_201_CREATED)
async def upload_file(file: UploadFile) -> dict[str, str]:
    dest = UPLOAD_DIR / f"{uuid.uuid4().hex}.bin"  # server-generated key, never file.filename
    total = 0
    try:
        async with aiofiles.open(dest, "wb") as out:
            while chunk := await file.read(CHUNK_SIZE):
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "File exceeds 10 MiB")
                if total == len(chunk) and not has_allowed_magic(chunk):
                    raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Unsupported file type")
                await out.write(chunk)
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    finally:
        await file.close()
    # Store Path(file.filename or "upload").name only as display metadata, never as a path.
    return {"key": dest.name}
```

Pair this with reverse-proxy and ASGI body limits (FAPI-100) so
oversized payloads are rejected as early as possible.

**When NOT to apply.** Tiny, strictly bounded payloads (a few KB)
already capped by the reverse proxy and FAPI-100 — even there, never
use `file.filename` as a filesystem path.
