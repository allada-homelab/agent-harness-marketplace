# software-factory: possible follow-ups

Nobody has decided to build these. Each entry says what is missing, since when, and what would make it worth doing. Take
an entry out when it is built or dropped, and link the pull request.

## Say on the board that an item should be in review

Noted 2026-12-25.

- **What:** "move to In Review" beside the tracker's status of an item whose pull request is ready while the tracker
  still has the item in progress.
- **Today:** the board says "mark it as started" when an item with a pull request was never started, and nothing about
  the review. The factory that this plugin replaces said both. The status stays wrong until a step writes to the tracker.
- **Worth doing when** others misread an item because its status was wrong for a day or more.
- **Where:** `behind` in `modules/software-factory/scripts/board.py`. The core knows no status "in review", because its
  name differs from tracker to tracker and some have none: each part would have to say which status means it.

## Show in the list what an agent answered to a person

Noted 2026-12-25.

- **What:** a mark such as `first read @mona: "not before Monday"` in `software-factory list`, on a pull request where a
  person objected and an agent answered "Not acting".
- **Today:** what a rule or a set would land waits for the user because of it, and the sidebar says so. The list does
  not, so "land the green ones" can take that pull request without the user having seen the objection.
- **Worth doing when** one lands that the user would have held back, or when the list is read more than the sidebar.
- **Where:** `build` in `modules/software-factory/scripts/rows.py`, with `ship.spoken`. It asks GitHub for the threads
  of each pull request, so measure it with a long list.

## Notice that a merged pull request was reverted

Noted 2026-12-25.

- **What:** "reverted by hello#9" in place of "live" for a pull request whose change was taken out again, and no
  landing of one that waits for it with `After: hello#7 live`.
- **Today:** once the revert is deployed, the pull request reads `live`: its commit is part of what runs, and so is the
  one that undoes it. A revert of the user's own is named beside it as live too; one by somebody else is not.
- **Why not yet:** there is no small sign that is sure. In three repos over three months, 17 commits on the default
  branch had git's line "This reverts commit …", and only 3 of them named what a pull request had brought in; the rest
  undid a step within a branch. Another 3 came from GitHub's Revert button and were squashed: they said "Reverts
  owner/repo#7" and had no line of git's. A revert can be reverted itself, and somebody else's lands without a look at
  the branch, which is read only when something of the user's own has landed.
- **Worth doing when** one is called live, or something lands after it, that had been reverted.
- **Where:** `brought` in `modules/software-factory/scripts/live.py` reads the commits of the default branch, without
  their messages.

## Say "waits no longer" once for each merge

Noted 2026-12-25.

- **What:** one line for a merged pull request whose deploy can't be seen, however often that deploy runs.
- **Today:** while the next deploy runs, the pull request waits again. When that one skips the step that would prove it
  too, "waits no longer" is said again, for up to seven days. In a trial, five pushes gave five lines.
- **Worth doing when** the lines annoy in a repo whose proving step is often skipped.
- **Where:** `_round` in `modules/software-factory/scripts/live.py`, which compares with the last look only.

## Go on with the other repos when one refuses to list its merges

Noted 2026-12-25.

- **What:** a repo that the login may no longer read is left out of the look at what is live, and named once.
- **Today:** a live check leaves such a repo out, but the core reads the commits of the default branch itself. When
  GitHub refuses that for one repo, the look ends there and the repos after it wait for the next one.
- **Worth doing when** a login loses its access to one repo while it follows merges in others.
- **Where:** `landed` in `modules/software-factory/scripts/live.py`.
