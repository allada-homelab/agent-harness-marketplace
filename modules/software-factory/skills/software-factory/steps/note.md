# note: write an item's state back to it

**One status note per item, changed in place,** whose first line is `**Factory status**`. In it: the stage, the PRs,
what it waits on, the link of the request for review and later the approval, and the question for the user, if there is
one. For a draft quote the packet's `Head:` line, or its `FAIL` lines, word for word. Wishes they give you in words go
there too: `Feedback <date>: …`.

**A second one for the brief,** whose first line is `**Factory brief**`: its lines above `--- detail ---`, its
acceptance criteria, and the link of the item's page. After the pick its first line ends with
`Picked: <letter> (<date>)`. An item without code gets its new text in place of a brief: above it the user's own text
stays, and there is no brief note.

**An ask without an item** has both notes in a file of its own, `~/.local/state/software-factory/asks/<key>.md`, where
the next session and its worker find them; name that file in the worker's brief. In place of the marks it has a line in
`user.md`: under "Waiting on you" while it waits for the user, and under "What you have decided" from the pick on.

**The marks:** `asks` while the item waits for the user; `picked` from the pick on, set in the same step that takes
`asks` off. When the tracker has no such mark, don't make one: `software-factory items picked <key>` notes here that
they picked or answered.

**The status:** started when a worker starts to build, done at `close`, nothing in between. A study leaves it as it is: a
target starts no build of an item that is started. While the user is asked to approve it stays as it is. The board says
which one still has to be marked as started.
