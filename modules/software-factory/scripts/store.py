"""The factory's own folder (`settings.state()`): which files are in it, and how one is read and written."""
import json
import os
from functools import partial

import ship
from settings import state as folder


def path(name):
    return folder() / name


# Each is called: store.ITEMS() is where the file is now.
USER = partial(path, "user.md")                          # what the user wants and has decided, kept by the main session
ITEMS = partial(path, "items.json")                      # items.py
READS = partial(path, "reads.json")                      # reads.py: when each part was read, what failed, what was said
REVIEWS = partial(path, "review-queue.json")             # review_queue.py
PAUSES = partial(path, "pauses.json")                    # pauses.py
PAUSE_ALL = partial(path, "pause-all.json")              # pauses.py: since when everything is paused
SETS = partial(path, "sets.jsonl")                       # asked.py: the sets the user started, one line for each change
PACKETS = partial(path, "packets.json")                  # packet.py: {pull request: the commit it was finished at}
LEFT = partial(path, "alone-left.json")                  # alone.py: {pull request: its commit, why it did not land}
USAGE = partial(path, "usage.json")                      # reads.py: how much of the plan's limits is used
WATCH = partial(path, "watch-state.json")                # watch.py: the open pull requests at its last look
REPORTED = partial(path, "watch-state-reported.json")    # what the watcher has said
LOCK = partial(path, "watch-state.lock")                 # the running watcher's process id, then its session's id
LIVE = partial(path, "live.json")                        # live.py
OWED = partial(path, "owed.json")                        # owed.py: the merged pull requests with a step still to do
READ = partial(path, "workers-read.json")                # workers.py: the last answer of each worker that was shown
STOPPED = partial(path, "workers-stopped.json")          # workers.py: {worker: until when a usage limit stops it}
LAST_PROMPT = partial(path, "last-prompt")               # empty: its time is when the user last typed something


def user():
    """What stands in user.md; "" without one."""
    return USER().read_text(encoding="utf-8") if USER().exists() else ""


def lines(path):
    """The lines of a file that only grows; [] without one."""
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def load(path, empty=dict):
    """What a JSON file holds, or `empty()` when there is none. Raises ship.Fail for one that can't be read."""
    try:
        return json.loads(path.read_text()) if path.exists() else empty()
    except (OSError, ValueError) as e:
        raise ship.Fail(f"{path} can't be read ({e}): move it away, then the factory starts a new one") from e


def save(path, data):
    """Writes the file whole, through a temporary one: nobody ever reads half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    half = path.with_suffix(f".{os.getpid()}.tmp")   # two programs that save at once never share one
    half.write_text(json.dumps(data, indent=1))
    half.replace(path)
