# agent-transcripts: an ingest that writes only what changed

*   **Author:** davidallada
*   **Status:** Accepted and built on 2026-12-26: [repair](https://github.com/allada-homelab/agent-harness-marketplace/pull/420), [exporter](https://github.com/allada-homelab/agent-harness-marketplace/pull/421), [ingest](https://github.com/allada-homelab/agent-harness-marketplace/pull/422), [search](https://github.com/allada-homelab/agent-harness-marketplace/pull/423)
*   **Date:** 2026-12-26
*   **Predecessor:** [transcripts-redesign.md](../transcripts-redesign/transcripts-redesign.md) (2026-10-31)

--------------------------------------------------------------------------------

## In short

Today every update of the parser or the schema rebuilds the whole index, which takes an hour, and
the hourly run takes two and a half minutes. Most of that time goes to two accidents in the code, to
82 containers an hour, and to rewriting rows that did not change.

The proposal: **parse in six processes, compare each session with its stored rows, and write only
the differences in one transaction.** The hourly run and a parser update become the same code path.
A new file is built only when there is nothing to compare with: the first index, a new schema and
`--rebuild`. The module gets shorter, 2,495 lines instead of 2,818 (about 900 new, 1,220 gone).

| | Today | Proposed |
|---|---|---|
| Update of the parser alone, 12 of the last 22 | 3,625 s; search refuses for 1,696 s of it | about 90 s; search keeps answering |
| Update with a new schema, 10 of the last 22 | the same | about 190 s; search keeps answering |
| Index part of an ordinary hour, 5 to 9 changed logs | 68 s (median of 9 runs in the journal, 37 to 167 s) | 1.7 s, or 3.8 s with a cold page cache (7 logs, on a copy) |
| The same with 20 logs and 194 MB, one hour in a hundred, both on a copy | 53 to 75 s | 3 to 5 s |
| Written to disk by that busy hour | 2.2 GB | 0.07 GB |
| Volume part of the hourly export, nothing new | 68 s | 1.2 to 1.6 s |
| Whole hourly run | 151 s (median of 59) | 9 to 21 s (5 runs on the live logs) |

**Decided on 2026-12-26:**

*   The proposed design gets built, in the four pull requests of the [rollout](#rollout).
*   A parser update builds no new file. That would cost about 100 s more and 6.6 GB for each of three
    or four updates a month, and would heal any damage and any mistake of the comparison. One
    condition switches it on later.
*   The three visible changes of the exporter are accepted (step 3 of the rollout).
*   The faults of `search.py` listed at the end get a pull request of their own after the ingest.

## The problem

Measured on a cache of 19,598 logs (16 GB) that gives 2.08 million messages and 731,000 tool calls,
on a machine with 12 virtual CPUs and 23 GB of memory.

**An update takes an hour, and search is down for 28 minutes of it.** That happened 22 times between
09-13 and 12-25: 12 releases raised `PARSER_VERSION`, 4 the schema and 6 both. Two accidents cause
three quarters of the 3,625 s:

1.  `_connect` runs `PRAGMA optimize` on the empty new database. SQLite then remembers "the
    full-text data table has 2 rows", so FTS5 scans its whole index for every segment that it merges
    away. Full text takes 1,696 s; without that number it takes 106 s.
2.  When a resumed session replaces its shorter copy, the ingest deletes the copy while the
    foreign-key indexes are dropped. SQLite then scans the whole table for each deleted message.
    Four files cost 1,147 s that way.

**The hourly run takes a median of 151 s, and 95% of it does not depend on what changed.** 46% goes
to the export, which starts 82 throwaway containers an hour, one or two for each docker volume,
although only 3 of the 40 to 50 volumes hold logs. 27% goes to `annotate`, which reads over 2 GB of
the message table in random order because its index lacks one column. 22% goes to an FTS5 `optimize`
that rewrites the whole full-text index and makes a later search at most a tenth of a second faster.

**Work that did not change is written again.** 14 of 16 replayed parser updates changed the text of
3% of the messages or fewer, yet each one wrote the whole index anew. All row ids changed too, so
references to messages in stored sweep results broke with every update.

**An hourly run does not always end where a rebuild would.** The code keeps the first copy of a
session that it meets and forgets the other one. 456 subagent sessions had lost the link to the call
that started them, and 31 of 60 random file histories ended in a different index than a rebuild.

**One odd file can stop every run, or empty the index without a word.** All of these were reproduced
on today's code:

| What happens | Today |
|---|---|
| A log holds half an emoji, or an object where an id belongs | Every run fails until the log is gone |
| A log's name is not valid UTF-8 | Every run fails until the copy in the cache is gone |
| The Python that runs it lacks `zstandard` | All dsh sessions leave the index, exit 0 |
| A folder of the cache cannot be read | Its sessions leave the index, exit 0 |
| One write fails because the disk is full for a moment | The run can exit 0 and leave search refusing until someone runs `fts` |

## What stays

The decisions of 2026-10-31 stand: Python on SQLite, FTS5 for search, a message's `ord` and the
`(harness, native_id)` key keep their meaning, tool results stay rows of their own, tables and
columns stay public, a second ingest exits 75, an older copy of the module refuses a newer index.

**One of them changes in its mechanism.** In October a parser update got a new file because "every
file would be re-parsed anyway, and a fresh generation is faster and keeps readers on a complete
index meanwhile". The second reason still holds, but one transaction in write-ahead mode gives the
same promise. The first is no longer true: a typical parser update in place takes about half the
time of a new file and writes 0.25 GB instead of 6.6. The swap of a finished file stays for the
first index, a new schema and `--rebuild`.

## Ten designs

Each was built as a working prototype, except where a measurement ruled it out early. All times are
for the full cache. "Busy hour" is the index part of an hourly run over the same 20 changed logs,
first with a warm, then with a cold page cache. "A month" adds up the index work of 720 hourly runs
and 6.4 updates, with as many changed bytes in each hour as in the last 30 days: nothing in 138 of
them, 10 MB in the median of the others. For today's code it is worked out from its journal, by the
number of changed logs. The indexes of 1 to 5 and of the C++ version were compared with today's or
with each other's: same sessions, messages, calls, events and search results.

| # | Design | Parser update | Busy hour | A month: time, written | Verdict |
|---|---|---|---|---|---|
| – | Today | 3,625 s | 53 to 75 s | 15 to 23 h, about 1.4 TB | |
| 1 | **Repair.** One process as today, without the accidents and the hourly waste | 468 s | 11 to 13 s | 72 to 92 min, 75 to 81 GB | The base of all the others |
| 2 | **Pool.** Six processes parse, one writes a new file | 146 s | 7 to 12 s | 34 to 56 min, 66 to 72 GB | Its workers are part of the proposal |
| 3 | **Shards.** Eight processes each build a piece of the new file, full text included, and one copies the pieces together | 65 s | 8 to 14 s | 30 to 45 min, 123 to 128 GB | No: writes FTS5's internal format by hand, and 12.7 GB per update |
| 4 | **Differences in place.** Six processes parse, one compares and writes what differs | about 90 s | 3 to 5 s | 29 to 46 min, 27 GB | **Proposed** |
| 5 | **Text in its own table** behind a view | as repair | as repair | – | Not now: only one kind of update gains (51 to 7 s when a column changes in every row), and scans of all text get slower (3.3 to 7.4 CPU s) |
| 6 | **One full-text table per harness or month** | – | – | – | No: `MATCH` over a `UNION ALL` view fails as soon as a query counts, groups or sorts by rank |
| 7 | **No full-text index**, search scans the text | about 100 s less | the same | – | No: 9 to 23 s per search. A close call: the transcripts show a dozen searches in the last 30 days |
| 8 | **Full text without tool results** | 74 s less than repair | the same | – | No: a search misses a median 46% of the sessions it finds today |
| 9 | **Hooks instead of a timer**, each finished turn is indexed at once | – | 28 to 60 s per hour in total | – | No: the poll must stay for containers, and a poll with nothing new costs 3 to 5 s, so there is nothing left to save. A skill that needs fresh data already runs `refresh` first |
| 10 | **Another language or engine.** Everything in C++; Tantivy or DuckDB instead of FTS5 or SQLite | 92 s in C++ | – | – | No: only parsing gets cheaper, for 1,624 lines of C++ and a build on every host; Tantivy is no faster than FTS5 with the same threads |

**What decides between 2, 3 and 4.** On seconds alone they are close. The proposal writes the least
by far, needs the least code, and an update goes through the same lines that every hourly run has
already exercised. Shards wins only on waiting: a new file is there two minutes earlier. That would
pay from about twelve waited-for updates a month on, or if most updates brought a new schema.

## The design

```text
raw/ -> sessions that are due -> 6 workers: parse, pick the copy to keep
                                        |
                                        | parsed sessions, over a pipe
                                        v
                                 1 writer, 1 transaction:
                                 compare with the stored rows, write what differs
                                 -> signals and flags -> full text -> commit
```

1.  **One container for all volumes.** It mounts them read-only, prints each file's size and time,
    and then streams the files that the cache lacks. Today it is one or two containers for each
    volume, and one new log makes it stream the whole volume.
2.  **A session is read as one unit.** All copies of a session are parsed together and judged before
    anything is written. The longest copy wins, and it takes the link to the call that started it
    from a copy that has one. When one copy changes, all of them are read again, so an hourly run
    ends where a rebuild would. Logs that share an id but hold different sessions all stay, in the
    order of their paths, because readers take the first.
3.  **Compare, then write.** A parsed message is paired with the stored one that has the same native
    id and role, in order where a harness repeats an id. A row that stays keeps its id. An `UPDATE`
    names only the columns that differ in that row, because SQLite rewrites the index entries of
    every column it names. Nothing refers to a tool call or an event, so when one of them differs
    the session's are written again as a block.
4.  **Workers only when there is much to read.** When more than 32 MB of logs are due besides the
    largest session, six processes parse. Each holds one result at most, because its `send` waits
    for the writer. An ordinary hour runs in one process. A killed worker ends the run with exit 1
    and nothing changed; the next run starts over.
5.  **One transaction.** Rows, full text, signals and flags are committed together. Until then every
    reader sees the index as it was before the run, search included. A killed run changes nothing.
6.  **A new file when there is nothing to compare with.** The first index, a new schema and
    `--rebuild` go through the same code into a private file, which the `transcripts.db` link then
    points to. So a migration step would never see data, and the list of them goes: the tables are
    declared once, with one version number.
7.  **Derived data reads only what it needs.** The index that `annotate` uses gets the missing
    column. Its keys are 16 digits instead of 64, and those of tool results sort behind all others,
    so the hourly scan reads 15 MB instead of 135. The signals queries start from the changed
    sessions. `optimize` on the full-text index is gone, and planner statistics are renewed at the
    end of a run once a table has grown tenfold.

### What today's ingest promises, and what becomes of it

| Today | Proposed |
|---|---|
| Readers keep a complete index during a rebuild | Kept, and search too, which today refuses for 28 minutes |
| A second ingest exits 75; an older module copy refuses a newer index | Kept |
| One bad log is recorded and never stops a run | Kept, and now true for the cases in the table above |
| `ord` and session keys never change meaning | Kept; row ids now stay as well, except across a new schema or `--rebuild` |
| A killed rebuild leaves the old index | Kept. A kill after today's swap leaves search refused until someone runs `fts`; that state is gone |
| A killed hourly run keeps the files it had finished | Dropped: the run starts over, which costs seconds |
| A log that cannot be read loses its session until the file changes | Changed: the stored session stays, and the next run tries again |
| Every update replaces a damaged index file | Changed: a run that SQLite ends with "damaged" builds a new file at once. Damage that SQLite does not notice stays until the next new schema or `ingest --rebuild` |

### What the review round changed

Seven reviewers attacked the merged design, each from one side: the comparison, crashes and full
disks, readers during a run, the whole `refresh` on real volumes, speed, simplicity, and 600
simulated hours with 18 updates. They found the faults of today's code listed above, and four
mistakes that were new:

*   A schema step in place showed readers empty new columns until the run ended. A new schema now
    gets a new file.
*   Planner statistics taken once, from an index of two sessions, made some searches 100 times
    slower for good. They are now renewed.
*   A session disappeared when its stored copy was deleted while the other copy could not be read.
    That copy is now tried again in every run.
*   A run whose errors hid its changes kept old `injected` flags. The flags are now computed after
    any change.

They also removed what no test, crash or measured second asked for: about 230 lines, and 125 more
with the single declaration of the schema.

Then three judges ranked all ten designs, each alone and from one side. All three put this one
first, and each found something that had to change before it:

*   **Speed.** The study had timed only a busy hour. In an ordinary one, on a cold cache, the scan
    of a scattered index cost 3 to 8 s, enough to make the pool cheaper over a month. The short,
    sorted keys of point 7 are the answer: 7 changed logs now take under 4 s cold instead of 6 to
    18.
*   **Correctness.** No comparison had looked at which log a reader gets when several share an id.
    After an hourly run it could be another one than after a rebuild; now it is the first path.
*   **Simplicity.** Today every update throws a damaged file away, and this design had lost that. It
    now builds a new file when SQLite reports damage.

The result was tested again from the start:

*   The module's tests pass on Python 3.12 and 3.14, 578 cases. Of today's 456 test functions 436
    are unchanged, 14 were adapted and 6 replaced; 20 are new, and 41 more cover the comparison.
*   The review, search and query commands that are installed today print the same on the new index,
    apart from the order of search hits with equal counts.
*   27,377 random histories of logs were compared 89,736 times with an index built from nothing, and
    600 simulated hours with 18 updates at three points. No difference.
*   2,563 kills, full disks and I/O errors in 16 situations left no half-written and no wrong index.

## What it costs

*   **Disk.** The write-ahead log grows to 0.11 GB in a typical parser update, to 1.9 GB when the
    text key of every message changes, and to 3.5 GB when a column changes in every row. A reader
    that stays inside one transaction keeps it at that size until it closes. After a new file, the
    old one stays until the next run.
*   **The comparison is new logic**, and the part where a mistake would hurt most. That is why its
    result was compared with a fresh build in every test. If it ever drifts, or if damaged files
    turn out to be common, one condition makes every parser update build a new file instead, in
    about 190 s.
*   **Damage can stay unseen.** Of 114 pages destroyed on purpose, 15 left a wrong index that no run
    reported; today the next update would have replaced it. Checking the whole file before an update
    would take longer than the 100 s that a new file adds.
*   **A new file is not built the fastest possible way**: about 190 s against 146 s for a loader
    written only for that case and 65 s for shards. At three new files a month that is about six
    minutes.
*   **The id of a deleted newest message can be used again.** Nothing stored refers to it by then
    except old sweep results, which every rebuild breaks today.

## Rollout

Four pull requests, in this order:

1.  **The hourly job in the dotfiles repo.** It starts the first installed copy of the module that
    it finds, not the newest. Once a newer copy of another harness has built the index, every
    hourly run fails with "newer than this code", and nobody is told: this happened on 12-26 and can
    happen again on the day the new ingest is released. The job should pick the newest copy, report
    a failure where a person sees it, call `refresh` once instead of three exports and an ingest,
    and get `CPUWeight=idle` and a shorter time limit.
2.  **The two accidents, in today's code.** Seven lines. An update then takes 558 s instead of 3,625
    s, and nothing else changes. This is also the version one would go back to.
3.  **Exporter.** One container instead of 82. Three things that a user can see change: a volume
    without logs no longer prints a warning, `export` exits 1 when a source could not be read, and
    `manifest.json` no longer lists empty volumes.
4.  **Ingest.** The design above with its tests: parser 19, schema 12. The first run after
    installing it builds a new file in about 190 s, and search answers from the old one meanwhile.
    With it go two `ORDER BY` in `review.py`, which relied on the order of row ids, and the parts of
    `SKILL.md` and the wiki that describe how the index is built.

**Way back:** install the previous version on every harness and run its `ingest --rebuild` once. An
old copy refuses the newer index on its own, and only that command replaces it.

## Small ideas that were measured and left out

| Idea | Gain | Why not |
|---|---|---|
| `msgspec` instead of `json` | 89 of 381 CPU s per update, no seconds: the writer is the limit then | One more package on every host |
| Workers that also compare, so that the writer only writes | An update in 65 s instead of about 90 | Every change then has a second form that travels between the processes: about 230 lines |
| Both together, the fastest update measured | An update in 46 s | Both reasons, for under three minutes a month |
| Hints that keep the raw logs out of the page cache | 28 s of a new file | Nothing in an hour, 4 s in an update |
| A larger FTS5 hash table | 16 to 31 s of a new file | Nothing in an hour or an update |
| Parse only the new end of a grown log | Part of 2 s per hour | A second parsing path that must agree with the first |
| Declare per parser update which logs it touches | Most of the parsing | 2 of 7 hand-written declarations missed a changed file |
| A stored digest per session, so that the writer skips what did not change | An update in 79 to 87 s instead of 85 to 98 | One more column, and a stale digest would hide a mistake |
| Shards' parallel loader only for new files | 2 minutes of a new file, three times a month | A second way to build the index, with FTS5's format written by hand |
| Indexing every six hours, exporting every hour | 10 to 24 minutes a month | The index would be up to six hours old for the skills that do not refresh it first |
| Threads in free-threaded Python | None | Processes were as fast and need no special build |
| Stored text compressed with zstd | 39% of the file | Ad-hoc SQL and `LIKE` could no longer read it |

## Found on the way, not part of this

*   Readers run several statements without a transaction. An update that lands between two of them
    can mix old and new rows; `BEGIN` once per command in nine files prevents it (15 lines, tested).
*   `search.py` turns grouped, prefix and `NEAR` queries into different ones: one recorded query
    returned 132,401 messages instead of 14,526.
*   `search.py` runs 22 `LIKE`s on every hit to count errors, also when nobody asked for them: 10 s
    instead of 4 s for a common word.
*   `sweep.py --session` takes 4.5 s because of a bad query plan; with another plan the same query
    takes 0.02 s.
*   All references to messages in the stored sweep results are dead, because every rebuild gave the
    messages new ids. One new sweep repairs them.
*   Nine sessions are stored twice, because their shorter copy is not an exact beginning of the
    longer.
*   `okf-wiki` reads the full-text table without checking that it is current.
*   No reader says how old the index is, although `meta.built_at` holds it. One line in `search.py`
    and `review.py` would have shown that the hourly job had stopped.
*   A log that got shorter at its source replaces the longer copy in `raw/` without a message, and
    `raw/` is the only copy once a harness has deleted its logs.
*   A file beside a log, such as saved tool output, that is copied one run after the log is not read
    until the log changes again. 20 logs from 09-26 to 10-30 had this, none since.
*   Mounting a volume by name creates it again when it has just been deleted. 10 of the 14 orphaned
    volumes that appeared after 12-24 were made during an hourly export. Removing them is a manual
    step; the new exporter reads the names right before it mounts them.
*   When `raw/` is a link to a disk that is not mounted, the cache looks empty and so does the index
    after the next run, today as well as in this design. The run after mounting it fills it again.

## How it was measured

*   **Twenty reviewers** each took one part of the ingest, measured it and tried ideas on it. The
    ten designs grew out of their findings.
*   **Six builders** made prototypes. Each had to pass the module's own tests, give the same content
    as the reference on a twentieth of the cache, and survive 40 kills at random points and 40
    random histories of logs that grow, move, fork and disappear, each compared with a fresh build.
*   **Seven attackers** then tried to break the merged design, and **three judges** ranked all ten;
    see above. The judges measured and tested on their own, and none saw another's result.
*   **Full-size times** come from one run at a time over the same frozen logs, with the page cache
    dropped before each run unless a line says "warm". The machine is a desktop that other work
    shares, so read differences below a tenth as noise. When other work used the whole machine, the
    same steps took up to twice as long: an update 188 s, a new file 252 s. Everything ran on this
    one Linux machine. Nothing in the design is Linux only, but it was not tried on macOS.
*   **Today's times** come from the journal of the hourly job: 59 runs from 12-23 to 12-25 and the
    full rebuild of 12-24.
