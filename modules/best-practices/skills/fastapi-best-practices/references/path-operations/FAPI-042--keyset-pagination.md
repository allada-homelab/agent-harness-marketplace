---
type: Best-Practice Rule
title: Use cursor (keyset) pagination for large collections; offset only for small bounded sets
description: Use bounded `limit + 1` cursor (keyset) pagination for large collections; offset only for small bounded sets.
tags: [performance, sql]
---

**What.** For any collection that can grow past a few thousand rows,
return an opaque `next_cursor` the client echoes back to fetch the next
page. Reserve `skip`/`limit` (offset) pagination for small, bounded,
admin-facing lists.

**Why.** SQL `OFFSET N` scans and discards N rows before returning the
page — at offset 100,000 that's effectively a table scan on every
request, and it gets slower the deeper you page. Keyset pagination
(`WHERE id > :last_seen ORDER BY id LIMIT :n`) is O(page size) regardless
of depth given an index, and it's stable under concurrent inserts (offset
pagination skips or repeats rows when the underlying set shifts).

**How.**

```python
from typing import Annotated
from fastapi import Query

@router.get("/events")
async def list_events(
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: str | None = None,
) -> Page[Event]:
    after = decode_cursor(cursor) if cursor else None
    # Fetch limit + 1 to detect whether another page actually exists (avoids
    # returning a spurious next_cursor on an exact-multiple final page).
    rows = await repo.page_after(after, limit + 1)      # WHERE id > after ORDER BY id LIMIT :limit + 1
    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = encode_cursor(items[-1].id) if has_more else None
    return Page(items=items, next_cursor=next_cursor)
```

Always cap `limit` with `ge=1, le=200` (or group query params into a
bounded Pydantic model, FAPI-097). Encode (and ideally sign) the cursor;
don't expose a raw primary key.

**When NOT to apply.** Small, fixed datasets where users genuinely need
to jump to "page 7" (an admin table of a few hundred rows). Offset
pagination is simpler and fine there — the cost only bites at scale and
depth.
