# Write a part

A part tells the factory about one tracker, one chat or one way of deploying. Here are `linear/`, `github-issues/`,
`plane/`, `ticket-files/` (tickets that are files in a repo), `slack/`, and `github-actions/`, a live check that reads a step
of a repo's own workflow. Yours lies in `~/.config/software-factory/parts/<name>/`; one there wins over one of the same name
here. It runs only when your settings name it under `parts`, and `software-factory check` says whether it can.

| In the folder | Needed | What it is |
|---|---|---|
| `part.toml` | yes | what the part is and what it can do |
| a program | | its **reader**, which lists items, messages or reviews |
| a program | | its **live check**, which knows whether a merged change runs |
| `words/<step>.md` | | what Claude should know at that step, such as how to close an item there |
| `repos.toml` | | facts about repos: `[repo."owner/name"]` tables with the settings that `software-factory settings` lists. Your own settings win |

```toml
contract = 1
about    = "Issues of one Example project"

[read]                                             # only with a reader
run     = ["python3", "read.py"]                   # started in this folder, without a shell
gives   = ["items"]                                # one or more of: items, signals, reviews
key     = '[A-Z][A-Z0-9]*-\d+'                     # what the key of an item looks like
closes  = "Fixes {key}"                            # the line of a pull request that finishes an item; else `Closes {key}`

[read.calls]                                       # the connector, and all its tools that only read
"Example Connector" = ["ListIssues", "SearchIssues"]

[live]                                             # only with a live check
run = ["python3", "live.py"]
```

Name the connector also when your reader uses the network itself: a worker may use none of its other tools.
Never put a password into `[part.<name>]` of the settings: `software-factory words` prints those lines.

## Each program

It gets one JSON object on standard input, prints one on standard output, and exits with 0. It only reads, and keeps no files. A
run may take 60 seconds and sees `PATH`, `HOME`, `LANG` and the variables that sign `gh` in. `python3` is 3.11 or newer.

When it can't read, it prints `{"error": "<one line that says what to do>"}`. Never give an empty list because a read failed: some
services answer a wrong password or project with one, so ask first whether you are signed in and the project is there. After an
error the last good answer stays, but no worker starts by itself on one of its items; the user is told, and the other parts go
on.

## The reader

It is given:

```json
{"contract": 1, "now": 1798127000, "settings": {"team": "EX"}, "me": {"github": "octocat"},
 "repos": ["octocat/hello"], "known": ["EX-12"], "prs": ["https://github.com/octocat/hello/pull/7"],
 "keep": {}, "answers": []}
```

- `settings`: the user's own table `[part.<name>]`.
- `repos`: the repos of the user's groups that are on, patterns such as `octocat/*` too. Empty: all of them.
- `known`: keys to say something about even when you would not list them: listed before and not over yet, typed by the user, or
  named in an open pull request. Leave out one that is no item of yours.
- `prs`: the user's open pull requests.
- `keep`: what you gave as `keep` the last time, `{}` at first.
- `answers`: the calls you asked for so far, each with its `server`, `tool`, `args` and `text`, or `error` in place of `text`.

It prints one of these:

```json
{"calls": [{"server": "Example Connector", "tool": "ListIssues", "args": {"limit": 50}}]}
{"items": [], "whole": true, "keep": {}, "said": "27 open"}
{"error": "not signed in: run /mcp and pick Example Connector"}
```

- `calls`: they are made side by side, then the reader is started again with every answer so far. 12 rounds and 120 seconds at
  most. Only a tool that `part.toml` names is called. These calls take an open session.
- A finished answer has each list that `gives` names. `whole`: whether nothing is missing. `keep`: anything, up to 1 MB.

An entry without what it needs is left out, and what is known of it stays as it was. So is an item that another part
lists already: a key belongs to one part. The user is told which. An optional field in a wrong form is dropped.

**An item**

| Field | Needed | |
|---|---|---|
| `key` | yes | as people type it: `EX-12`, `octocat/hello#12` |
| `title`, `url` | yes | |
| `state` | yes | `open`, `started`, `landed` (merged, holds up nobody, but the tracker still wants something), `done` or `dropped` |
| `word` | yes | the tracker's own name for that state |
| `by` | yes | who wrote its text: `{"name": "mona", "trusted": true, "user": false}`. Trusted is somebody who may push to the repo or belongs to the team, never an app or bot that copies what others wrote. When you can't tell, `false`: it then never starts by itself. `user`, which may be left out: `true` when it is the user's own account, never judged by its name |
| `repo` | | `owner/name` |
| `mine` | | `true`, or `false` when it is somebody else's. Leave it out when it is nobody's |
| `marks` | | any of `groomed`, `picked` and `asks` (it waits for the user's answer, or, with `landed`, for their own test). Where the tracker has none for `picked`, let `words/note.md` name `software-factory items picked <key>` |
| `needs` | | what must be done first: `[{"key": "EX-9", "state": "open"}]`. A state you can't see is `unknown`. Its own sub-items belong here too, with `"sub": true`: they hold back its start, but not a pull request it already has |
| `prs` | | addresses of the pull requests that the tracker itself ties to it |
| `priority`, `due` | | 1 (most urgent) to 4; `2026-12-28` |
| `group` | | its cycle or milestone: `{"name": "Cycle 42", "ends": "2026-12-28", "when": "now"}`, or `"next"` |
| `repo_path` | | for an item that is a file in its repo |

**A signal** is something that somebody said to the user. It needs an `id` that never changes, a `kind`, and `prs` or a `key`. The
kind is `words` (somebody answered) or `asked` (the user's own request for a review is there). It may have `by`, `text`, `url`,
`at` in seconds, and `about`. The words of the user's own account count as the user's answer, so set `user` in `by` where you
can.

**A review** is a pull request that somebody asked the user to look at: `pr`, its address. It may have `at` and `about`.

`about` is whatever your own `words/ask.md` needs to answer there, such as the id of a message.

## The live check

It is given `{"contract", "now", "settings", "merged", "keep", "answers"}`, of which `settings` and `keep` are as for a
reader. `merged` holds the user's merged pull requests that are to be looked at: `pr`; `sha`, the commit that brought it
into the default branch; `at`, when, in seconds; `files`, its first 100 files. It prints:

```json
{"live": [{"pr": "https://github.com/octocat/hello/pull/7", "state": "waiting", "say": "the deploy runs"}], "keep": {}}
```

`state` is the worst of what the change deploys: `failed` (its last deploy did), `waiting`, `unknown` (it deploys, but you can't see
all of it run), `live`, or `none` (it deploys nothing). A live check can't ask for calls. When it can't read some of
them, it leaves those out and says why in `error` beside `live`, in one line or a list of them, one for each thing that
is wrong: they stay as they were, and the user hears of each once. Keep its text the same from look to look: one that
holds a time or the id of a request is a new trouble each time, and none of them lasts long enough to be told.
