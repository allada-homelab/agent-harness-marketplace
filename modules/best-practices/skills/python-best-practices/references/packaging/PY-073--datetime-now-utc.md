---
type: Best-Practice Rule
title: Use `datetime.now(UTC)`; never `datetime.utcnow()`
description: "`datetime.now(UTC)` / always-aware datetimes; `datetime.utcnow()` and `datetime.utcfromtimestamp()` are deprecated as of 3.12. Pair with ruff `DTZ` (in PY-094's list)."
tags: [deprecation, compatibility]
---

**What.** Always construct timezone-aware datetimes. `datetime.utcnow()`
and `datetime.utcfromtimestamp()` are deprecated as of Python 3.12
(active `DeprecationWarning` on each call) and produce **naive**
datetimes — which silently misbehave at system boundaries.

```python
# RIGHT — 3.11+
from datetime import datetime, UTC
now = datetime.now(UTC)                          # tz-aware

# RIGHT — 3.10 fallback
from datetime import datetime, timezone
now = datetime.now(timezone.utc)                 # tz-aware

# WRONG — deprecated, produces naive datetime
now = datetime.utcnow()                          # DeprecationWarning in 3.12+

# WRONG — also naive
now = datetime.now()                             # local-time, no tz info
```

For Unix timestamps:

```python
# RIGHT
datetime.fromtimestamp(ts, tz=UTC)

# WRONG — deprecated, naive
datetime.utcfromtimestamp(ts)
```

**Why.** The silent danger of naive datetimes is that they *look*
correct everywhere they're constructed but blow up at boundaries:

1. **Comparison with aware datetimes raises `TypeError`.** `naive < aware` errors out with `can't compare offset-naive and offset-aware datetimes`. The error often surfaces months after the naive value was introduced — once the data hits a comparison with a value loaded from a tz-aware source (Postgres `timestamptz`, an ISO 8601 API response).
2. **`datetime.utcnow()` is misleadingly named.** It returns the current UTC time, but the resulting object has *no `tzinfo`* — it's a naive datetime that happens to represent a UTC moment. Code that does `naive_utcnow.timestamp()` then assumes local time and silently shifts the value by your local UTC offset. The result is wrong by hours, and there's no warning.
3. **Database round-trips lose information.** A naive datetime written to a `timestamptz` column gets interpreted as local time by some drivers and as UTC by others. Read it back and it's shifted; nobody can tell where the shift came from. Tz-aware datetimes are unambiguous in every direction.

The official fix is documented at length by Miguel Grinberg
("[It's time for a change: datetime.utcnow() is now deprecated](https://blog.miguelgrinberg.com/post/it-s-time-for-a-change-datetime-utcnow-is-now-deprecated)")
and Simon Willison's [TIL on the same topic](https://til.simonwillison.net/python/utcnow).

**How.**

```python
from datetime import datetime, UTC, timezone

# Python 3.11+ — UTC sentinel exists in the datetime module
def now_utc() -> datetime:
    return datetime.now(UTC)

# 3.10 — use timezone.utc
def now_utc_py310() -> datetime:
    return datetime.now(timezone.utc)

# Parsing an ISO string from an API
from datetime import datetime
dt = datetime.fromisoformat("2026-05-26T10:00:00+00:00")   # tz-aware
assert dt.tzinfo is not None

# Storing in Postgres via psycopg / SQLAlchemy
# - column type: TIMESTAMPTZ
# - value:       datetime.now(UTC)         (tz-aware; unambiguous)
```

For sites that already have naive datetimes flowing through them
(legacy databases, old API responses), wrap conversions at the
boundary:

```python
def assume_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt
```

Select the ruff `DTZ` family, which is in PY-094's list, to detect new
naive constructions in CI. It costs little to have on: on ten real
projects it reported very little. It is worth it because a naive datetime
can fail far from the line that made it, and `DTZ` points at that line.

**When NOT to apply.** Two narrow cases:

1. **Wall-clock-local display.** Code that intentionally formats a datetime in the user's local time for display (e.g. "scheduled at 3:00 PM local") still needs to *compute* in tz-aware UTC, then `astimezone(local_tz)` for rendering. Don't reach for `datetime.now()` (naive local) as a shortcut — it strips the tz info and you can't recover it.
2. **A single throwaway script that never persists or transmits the datetime.** `datetime.now()` to print "started at ..." in a 10-line script is fine. The rule kicks in the moment a datetime crosses a boundary.
