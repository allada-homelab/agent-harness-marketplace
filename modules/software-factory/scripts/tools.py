"""What two tools of the user know: which session works on what (switchboard), and what their own reviews of a pull
request (PR) said (the skill dual-agent-pr-review). No other file names these two, so that others can take their place.
Each answer is plain data, or ship.Fail when the tool can't be asked."""
import json
import os
import re
import shlex
import shutil
import sqlite3
import subprocess
import time
import tomllib
from contextlib import closing
from pathlib import Path

import ship

# switchboard

PIDLESS_LIVE = 12 * 3600   # a session without a process id counts as open this long after it was last seen
QUIET_AFTER = 3600         # a session that says what it does, seen longer ago than this, is not shown
NO_CLAIMS = ("switchboard is not in use on this computer, so nobody can say which session works on what: "
             "`/plugin install switchboard@agent-harness-marketplace`, then `/reload-plugins`")


def claims(now):
    """{"ticket:EX-12", "pr:hello#7" or "task:demo": its claim}. A claim has a `purpose` and a `holder` in words,
    `since`, `alive`, and `lapsed`, the seconds since its time ran out: 0 for one that is alive or that ended with its
    session. A task counts only when its purpose starts with `factory:`. `pr:7` could be in any repo and is left out."""
    found = {}
    for r in _rows("SELECT l.*, s.id AS session, s.pid, s.ended_at, s.last_seen FROM leases l"
                   " LEFT JOIN sessions s ON s.id = l.holder WHERE l.resource LIKE 'ticket:%'"
                   " OR l.resource LIKE 'pr:%#%' OR (l.resource LIKE 'task:%' AND l.purpose LIKE 'factory:%')"):
        # The user can hold one themselves, from a terminal: `human:mona`.
        held = r["holder"].startswith("human:") or (r["session"] is not None and _open(r, now))
        found[r["resource"]] = {"purpose": r["purpose"] or "", "holder": r["holder_name"], "since": r["since"],
                                "alive": held and r["expires"] > now, "lapsed": now - min(r["expires"], now)}
    return found


def claim(name, purpose):
    """The command that claims `name`, as `claims` writes it. A session has to run it itself: the claim is its own and
    ends with it. 72 hours, because one that waits at a dialog makes no call that would renew a shorter claim."""
    return f"switchboard lease {shlex.quote(name)} acquire --ttl 72h --purpose {shlex.quote(purpose)}"


def branches(now):
    """{(repo in small letters, branch): session name} for every open session, so a PR's head branch says who has it
    open. Whether anybody works there it does not say."""
    return {place: r["name"] for r in _rows("SELECT * FROM sessions") if _open(r, now) for place in _places(r)}


def doing_sessions(now):
    """[(name, what it says it does, its places as in `branches`)] for each open session but this one that has no claim
    on an item or PR."""
    rows = [r for r in _rows("SELECT * FROM sessions s WHERE coalesce(doing, '') != '' AND last_seen > ? AND NOT EXISTS"
                             " (SELECT 1 FROM leases l WHERE l.holder = s.id AND l.expires > ?"
                             " AND (l.resource LIKE 'ticket:%' OR l.resource LIKE 'pr:%'))", now - QUIET_AFTER, now)
            if _open(r, now)]
    mine = lineage() if rows else set()
    return [(r["name"], r["doing"], _places(r)) for r in rows if r["pid"] not in mine]


def _places(session):
    """[(repo in small letters, branch)] for each GitHub repo that its clone knows, which for a fork are two."""
    if not session["repo"] or not session["branch"]:
        return []
    urls = subprocess.run(["git", "-C", session["repo"], "config", "--get-regexp", r"^remote\..*\.url$"],
                          capture_output=True, text=True).stdout
    return [(repo.lower(), session["branch"]) for repo in re.findall(r"([\w.-]+/[\w.-]+?)(?:\.git)?/?$", urls, re.M)]


def _rows(sql, *values):
    """Reads its file, because its commands print sentences, and its own way to open the file may change it."""
    file = Path(os.environ.get("SWITCHBOARD_HOME") or Path.home() / ".switchboard") / "switchboard.db"
    if not file.exists():
        raise ship.Fail(NO_CLAIMS)
    # mode=ro can't make the -wal and -shm files, and switchboard's last writer deletes them. Without a -wal file every
    # change is in the main file, which `immutable` reads exactly.
    how = "mode=ro" if file.with_name(f"{file.name}-wal").exists() else "immutable=1"
    try:
        with closing(sqlite3.connect(f"{file.as_uri()}?{how}", uri=True)) as db:
            db.row_factory = sqlite3.Row
            return db.execute(sql, values).fetchall()
    except sqlite3.Error as e:
        raise ship.Fail(f"{file} can't be read ({e}), so nobody can say which session works on what: "
                        "try again, then see what `switchboard who` says") from e


def _open(session, now):
    if session["ended_at"] is not None:
        return False
    if not session["pid"]:
        return now - session["last_seen"] < PIDLESS_LIVE
    try:
        os.kill(session["pid"], 0)
    except ProcessLookupError:
        return False
    except PermissionError:   # it runs, as another user
        pass
    return True


def lineage():
    """This process and those above it: the session that asks is one of them."""
    every = processes()
    pid, seen = os.getpid(), set()
    while pid > 1 and pid not in seen:
        seen.add(pid)
        pid = every[pid]["parent"] if pid in every else 0
    return seen


def processes():
    """{process: its `parent`, whether it has a `terminal`, its `age` in seconds and its `command`} for all on this
    computer. One whose parent has ended is a child of process 1. One that has ended itself, but that its parent has not
    cleared yet, is not among them."""
    try:
        out = subprocess.run(["ps", "-axww", "-o", "pid=,ppid=,stat=,tty=,etime=,command="], capture_output=True,
                             text=True, errors="replace", timeout=10).stdout
    except FileNotFoundError:   # in many containers
        raise ship.Fail("`ps` is not installed, so nobody can say what runs on this computer: install the package "
                        "procps") from None
    found = {}
    for pid, parent, terminal, days, clock, command in re.findall(
            r"^ *(\d+) +(\d+) +[^\sZ]\S* +(\S+) +(?:(\d+)-)?([\d:]+) +(.*)$", out, re.M):
        age = int(days or 0) * 86400 + sum(int(n) * 60 ** i for i, n in enumerate(reversed(clock.split(":"))))
        found[int(pid)] = {"parent": int(parent), "terminal": bool(terminal.strip("?-")), "age": age,
                           "command": command}
    return found


# The dual review. Each run has a folder `<repo>-pr7-YYYYmmdd-HHMMSS`; one that somebody renamed counts no more.

STAYS_OPEN = ("blocking", "unresolved", "needs-check", "non-blocking")   # what its judge writes for a finding to act on
STOPPED_AFTER = 3600   # a reviewer has 40 minutes for a round, and writes nothing before its end
NO_REVIEWER = ("the plugin dual-agent-pr-review is not there: "
               "`/plugin install dual-agent-pr-review@agent-harness-marketplace`")


def stopped(run):
    """Whether an unfinished review goes on no more: nothing has been written in its folder for STOPPED_AFTER."""
    return time.time() - max(file.stat().st_mtime for file in run["folder"].rglob("*")) > STOPPED_AFTER


def no_reviewer():
    """NO_REVIEWER when nobody can run a dual review here, else "", also when Claude Code does not say. A session keeps
    the PATH that it began with, so a missing command alone does not show it."""
    if shutil.which("dual-review"):
        return ""
    try:
        said = subprocess.run(["claude", "plugin", "list", "--json"], stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=60).stdout
        there = [one["id"].partition("@")[0] for one in json.loads(said) if one["enabled"]]
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return ""
    return "" if "dual-agent-pr-review" in there else NO_REVIEWER


def review_of(pr):
    """The newest finished one of `runs`, or None without one, with its `open` findings and the files that `changed`
    since."""
    if not (last := _newest(pr)):
        return None
    return {**last, "open": still_open(last["folder"]), "changed": _changed(pr, last)}


def unreviewed(pr):
    """The files whose code differs from what the PR's newest finished review read, or None when none read it."""
    last = _newest(pr)
    return _changed(pr, last) if last else None


def no_review(pr, facts):
    """Whether the PR's repo asks for a review that its present code has not had."""
    return ship.asks_review(pr, facts) and unreviewed(pr) != []


def runs(pr):
    """Each review of the PR, oldest first: its `folder`, the `sha` it read, and whether it is `finished`."""
    found = []
    for about in _runs_folder().glob(f"*-pr{pr['number']}-????????-??????/pr.json"):
        said, folder = _read(about), about.parent
        if said["url"] == pr["url"]:
            # final.md is written last.
            found.append({"folder": folder, "sha": said["headRefOid"], "finished": (folder / "final.md").exists()})
    return sorted(found, key=lambda run: run["folder"].name[-15:])


def _runs_folder():
    """Where the dual review keeps its runs: as its environment says, or its settings, or in its usual place."""
    own = Path(os.environ.get("DUAL_REVIEW_CONFIG") or "~/.config/dual-review").expanduser()
    home = Path("~/.claude/dual-review").expanduser()
    files = [file for file in (own / "account.toml", own / "user.toml") if file.exists()]   # the first one wins
    if not files and (home / "settings.json").exists():   # from before 0.13; the others end it
        files = [home / "settings.json"]
    said = [os.environ.get("DUAL_REVIEW_RUNS"), *(_read(file).get("runs") for file in files)]
    return Path(next(filter(None, said), home / "runs")).expanduser()


def _sides(folder):
    """The names of a run's reviewers, one or two, as its files spell them."""
    about = folder / "reviewers.json"
    # Before 0.13 the first was always Claude.
    return [one["name"] for one in _read(about)["sides"]] if about.exists() else ["claude", "codex", "agy", "sonnet"]


def readers(folder):
    """The names of those who read the PR in a run: a reviewer, or the one that took over from it."""
    names = []
    for side in _sides(folder):
        if (folder / "round1" / f"{side}.json").exists():
            status = folder / "round1" / f"{side}.status"
            # Before 0.13 only Sonnet took over, and the status named its model.
            other = re.match(r"ok — (?:by ([\w-]+),|peer: )", status.read_text(encoding="utf-8")) if status.exists() else None
            names.append(other[1] or "sonnet" if other else side)
    return names


def findings(folder):
    """What the reviewers of a run found, then the blockers of the review before it that nobody reported again: dicts with
    `id`, `severity`, `file`, `line`, `title`."""
    files = [folder / "round1" / f"{side}.json" for side in _sides(folder)]
    pairs = folder / "pairs.json"
    carried = _read(pairs).get("carried", []) if pairs.exists() else []
    return [*(finding for file in files if file.exists() for finding in _read(file)["findings"]),
            *({"severity": "blocking", **finding} for finding in carried)]


def read_by(run):
    """The diff that a review read."""
    return (run["folder"] / "diff.patch").read_text(encoding="utf-8", errors="replace")


def code(patch):
    """{path: its lines, without line numbers and hashes} for each file of a diff that runs before it or after it."""
    return {path: lines for path, (_, lines) in _files(patch).items()}


def _files(patch):
    """{path: ([its hash before, and after], what `code` gives for it)}. GitHub writes more characters of a hash than git
    does, so it is cut to 7. A diff shows no line of a binary, so its hash stands for them."""
    files, hashes, lines = {}, [], []
    for line in patch.split("\n"):   # splitlines() would end a line at a form feed too
        if line.startswith("diff --git "):
            paths, hashes, lines = line.split(" b/"), [], []
            if not all(map(ship.NOT_RUN.search, paths)):
                files[paths[-1]] = hashes, lines
        elif line.startswith("index "):
            hashes += [name[:7] for name in line.split()[1].split("..")]
        elif line.startswith("Binary files "):
            lines.append(f"+{hashes[1]}")
        elif line and not line.startswith(("@@", "similarity index ")):
            lines.append(line)
    return files


def _newest(pr):
    return next((run for run in reversed(runs(pr)) if run["finished"]), None)


def still_open(folder):
    """The findings of a run that its judge did not drop: those to act on."""
    raised = {f["id"]: f for f in findings(folder)}
    decisions = folder / "decisions.json"
    if not decisions.exists():
        return list(raised.values())   # nothing says what became of them
    return [raised.get(name, {"id": name}) for name, said in _read(decisions).items()
            if isinstance(said, dict) and said.get("as") in STAYS_OPEN]


def _changed(pr, run):
    if run["sha"] == pr["headRefOid"]:
        return []
    was = _files(read_by(run))
    try:
        now = _files(ship.run("pr", "diff", pr["url"]))
    except ship.Fail as e:
        if "HTTP 406" not in str(e):
            raise
        return sorted(was)   # GitHub shows no diff this large: nobody can say what stayed the same
    return sorted(path for path in was | now if path not in was or path not in now or not _same(was[path], now[path]))


def _same(was, now):
    """Whether two diffs change a file in the same way. When the base changed it in between, a rebase or a merge brought
    that in, so only the added and removed lines count, and the mode. Else the file itself has to be the same."""
    (hashes, lines), (now_hashes, now_lines) = was, now
    if hashes[:1] == now_hashes[:1] and hashes != now_hashes:
        return False
    return _edits(lines) == _edits(now_lines)


def _edits(lines):
    return [line for line in lines if line.startswith(("+", "-", "new mode ", "new file mode "))]


def _read(file):
    """A file of the dual review."""
    try:
        return (tomllib if file.suffix == ".toml" else json).loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ship.Fail(f"{file} can't be read ({e}): the dual review uses it, so mend it or move it away") from e
