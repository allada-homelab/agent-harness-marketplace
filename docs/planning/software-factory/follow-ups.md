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
