"""Whether the user is away, and since when: then the factory is in quiet mode.

It is quiet when the user's last prompt (the time of the file `last-prompt`, which hooks/last-prompt touches) is over
AWAY_OFF_HOURS old outside working hours, Monday to Friday 08:00 to 19:00 on this computer's clock, or over AWAY old at
any time. Any prompt ends it. Before the first prompt it is never quiet.

In quiet mode the watcher looks every QUIET_POLL seconds, wakes the main session only for what can't wait and holds the
rest for the digest (`digest_due`); trackers and chats are not read, the sidebar shows `quiet since HH:MM`, and no
worker starts by itself. Quiet is about what is said to the user: a set that they started (asked.py) goes on."""
from datetime import datetime

import store

HOURS = (8, 19)            # working hours
AWAY_OFF_HOURS = 3600      # no prompt this long outside working hours: quiet
AWAY = 3 * 3600            # no prompt this long at any time: quiet
QUIET_POLL = 900           # the watcher looks at GitHub this often while quiet


def last_prompt():
    file = store.LAST_PROMPT()
    return file.stat().st_mtime if file.exists() else None


def working(t):
    d = datetime.fromtimestamp(t)
    return d.weekday() < 5 and HOURS[0] <= d.hour < HOURS[1]


def is_quiet(t, last):
    return last is not None and t - last > (AWAY if working(t) else AWAY_OFF_HOURS)


def since(now, last):
    """When quiet mode began, to the minute, or None when it is not quiet."""
    if not is_quiet(now, last):
        return None
    t = now
    while is_quiet(t - 60, last):
        t -= 60
    return t


def digest_due(now, last, seen, given):
    """Whether it is time for the digest, all that was held back. `seen`: when the quiet period that the watcher last
    saw began, None without one; `given`: when the last digest was given, 0 without one. It is due with the first prompt
    after a quiet period that began after the last digest, and on a weekday from 08:00, once that day, as long as the
    user has not prompted since 08:00."""
    d = datetime.fromtimestamp(now)
    eight = d.replace(hour=HOURS[0], minute=0, second=0, microsecond=0).timestamp()
    if not is_quiet(now, last):
        return seen is not None and seen > given
    return d.weekday() < 5 and last < eight <= now and given < eight
