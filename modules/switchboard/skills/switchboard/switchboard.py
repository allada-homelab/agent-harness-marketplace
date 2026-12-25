"""switchboard: coordination for concurrent agent sessions (Claude Code, pi, dsh) on one machine.

State is one SQLite file under $SWITCHBOARD_HOME (default ~/.switchboard). Commands:

  who [--all] | show SESSION | find TERM | whoami | doing TEXT | name NEW
  post TEXT [--to NAME] [--topic T] [--wait DUR] | reply ID TEXT | inbox [--wait DUR]
  feed [-n N] [--all] [--id N]
  ledger add TEXT [--rollback R] [--resource RES] | ledger undone ID | ledger ls [--open] [-n N] [--resource RES] [-v]
  stack|lease RES  status|join|leave|wait|acquire|renew|release|kick ...
  digest
  hook session-start|prompt|pre-tool|post-tool|stop   (reads hook JSON on stdin)

Adapters are Python files in $SWITCHBOARD_HOME/adapters/; each defines one leased resource.
`stack` is the lease on the resource of the one installed adapter.
One thing is enforced: the pre-tool hook denies a Bash command that starts, stops, resets or
migrates an adapter's resource unless this session holds its lease, and each tool call by the
holder renews the lease. Everything else is advisory.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sqlite3
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get("SWITCHBOARD_HOME") or Path.home() / ".switchboard")
DB_PATH = HOME / "switchboard.db"
# Claude Code's own per-process session registry (pid -> name, status). Internal and
# undocumented, so it is only ever read for display and every field is optional.
CLAUDE_SESSIONS = Path(os.environ.get("SWITCHBOARD_CLAUDE_SESSIONS") or Path.home() / ".claude" / "sessions")
ADAPTER_DIR = HOME / "adapters"

# A session with no pid (a human at a terminal) counts as live this long after its last command.
PIDLESS_LIVE_SECS = 12 * 3600
MIN_LEASE_MIN = 60
USER_LEASE_MIN = 120  # a lease the user holds: no tool call renews it, so it ends then
TURN_MIN = 12  # each place in the queue of a free resource; longer than a 10-minute foreground command
# A lapsed lease stays with its holder while the resource is in use, until that session was quiet this long.
IN_USE_QUIET_MIN = 120
IN_USE_EXTEND_MIN = 15
WAIT_POLL_SECS = 15
FEED_MAX_DELIVER = 8
POST_MAX_CHARS = 2000
REPLY_POLL_SECS = 5
# `who` folds away live sessions quiet longer than this; `who --all` shows them.
IDLE_HIDE_SECS = 6 * 3600
# A session this old with an unset or outdated `doing` is reminded, at most this often.
STATUS_NUDGE_AFTER_SECS = 10 * 60
STATUS_NUDGE_EVERY_SECS = 3600
EXPIRED_LEASE_WARN_EVERY_SECS = 15 * 60
LAST_SEEN_THROTTLE_SECS = 30
PROMPT_MAX_CHARS = 1000
# A direct post its reader has not seen after this long is reported to its author, once.
UNSEEN_AFTER_SECS = 15 * 60
# Text the harness submits as a prompt: a background task's or another session's report, not the user.
HARNESS_PROMPT = re.compile(r"\s*(<(task-notification|agent-message|cross-session-message)\b|\[Cross-session idle notice\])")

TICKET = re.compile(r"\b(?!(?:UTF|SHA|ISO|RFC|HTTP|TLS|PEP|GPT|CVE)-)[A-Z][A-Z0-9]{1,5}-\d{2,6}\b")
AUTO_TOPICS = ("lease", "ledger", "pr")  # the posts switchboard writes itself
PR_URL = re.compile(r"https://github\.com/[\w.-]+/[\w.-]+/pull/\d+")
# Bash commands after which a session's branch or worktree may have changed.
MOVES = re.compile(r"\bgit\s+(checkout|switch|worktree\s+add)\b|\bpr-flow\s+start\b|\bgh\s+pr\s+checkout\b")
HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1[^\n]*\n.*?\n[ \t]*\2(?=\n|$)", re.S)
QUOTED = re.compile(r"\"(?:\\.|[^\"\\])*\"|'[^']*'")
SEGMENT_SPLIT = re.compile(r"&&|\|\||[;|\n]")
OPEN_PR_WORDS = (("gh", "pr", "create"), ("pr-flow", "open"))


def opens_pr(cmd: str) -> bool:
    """True when a command segment actually invokes `pr-flow open` / `gh pr create`.

    Heredoc bodies and quoted text are dropped first, so a note that merely quotes the
    command (`cat <<EOF ... pr-flow open ... EOF`, `echo "gh pr create"`) never matches.
    """
    cmd = QUOTED.sub('""', HEREDOC.sub("", cmd))
    for segment in SEGMENT_SPLIT.split(cmd):
        words = [w for w in segment.split() if not re.fullmatch(r"\w+=\S*", w)]
        for head, *rest in OPEN_PR_WORDS:
            if words[:1] == [head]:
                tail = words[1:]
                while tail and tail[0].startswith("-"):  # `pr-flow -C <path> open`, `gh -R o/r pr create`
                    tail = tail[2:] if tail[0] in ("-C", "-R") else tail[1:]
                if tail[: len(rest)] == rest:
                    return True
    return False
HOOK_EVENTS = ("session-start", "prompt", "pre-tool", "post-tool", "stop")

# SCHEMA[i] migrates user_version i to i + 1 and ends by setting that version. Nothing here uses
# `todos` (the board is gone), but sessions still running a version before 0.11.0 read it.
SCHEMA = [
    """
    CREATE TABLE sessions (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, pid INTEGER, cwd TEXT, repo TEXT, branch TEXT,
        doing TEXT, started_at REAL NOT NULL, last_seen REAL NOT NULL, ended_at REAL,
        end_reason TEXT, feed_cursor INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, author TEXT NOT NULL,
        author_name TEXT NOT NULL, to_session TEXT, topic TEXT, body TEXT NOT NULL
    );
    CREATE TABLE todos (
        id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, project TEXT, status TEXT NOT NULL,
        owner TEXT, owner_name TEXT, link TEXT, note TEXT, created_by TEXT,
        created_at REAL NOT NULL, updated_at REAL NOT NULL
    );
    CREATE TABLE leases (
        resource TEXT PRIMARY KEY, holder TEXT NOT NULL, holder_name TEXT NOT NULL,
        purpose TEXT, since REAL NOT NULL, expires REAL NOT NULL
    );
    CREATE TABLE queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT, resource TEXT NOT NULL, session TEXT NOT NULL,
        name TEXT NOT NULL, est_min INTEGER NOT NULL, purpose TEXT, joined_at REAL NOT NULL,
        UNIQUE (resource, session)
    );
    CREATE TABLE ledger (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, session TEXT NOT NULL,
        name TEXT NOT NULL, resource TEXT, kind TEXT NOT NULL, body TEXT NOT NULL,
        rollback TEXT, observed TEXT
    );
    PRAGMA user_version = 1;
    """,
    # What each session touched over time, for `show` and `find`: worktree, branch, pr, ticket,
    # prompt, doing. The newest row of a kind is its current value.
    """
    ALTER TABLE sessions ADD COLUMN transcript TEXT;
    ALTER TABLE sessions ADD COLUMN nudged_at REAL;
    CREATE TABLE activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL, ts REAL NOT NULL,
        kind TEXT NOT NULL, value TEXT NOT NULL
    );
    CREATE INDEX activity_by_session ON activity (session, kind, id);
    PRAGMA user_version = 2;
    """,
    # A direct post answering another (`reply`), so `post --wait` can find the answer.
    """
    ALTER TABLE posts ADD COLUMN reply_to INTEGER;
    PRAGMA user_version = 3;
    """,
    # claude, pi or dsh (NULL for a human or a session from before): only Claude can be woken.
    """
    ALTER TABLE sessions ADD COLUMN harness TEXT;
    PRAGMA user_version = 4;
    """,
    # Speed up live-session lookup by pid; throttle repeated expired-lease warnings.
    """
    CREATE INDEX IF NOT EXISTS sessions_live_pid ON sessions (pid) WHERE ended_at IS NULL;
    ALTER TABLE leases ADD COLUMN warned_at REAL;
    PRAGMA user_version = 5;
    """,
    # What a post is about, so it reaches only the sessions it concerns. NULL in a post by a session
    # that still runs an older version.
    """
    ALTER TABLE posts ADD COLUMN repo TEXT;
    ALTER TABLE posts ADD COLUMN resource TEXT;
    PRAGMA user_version = 6;
    """,
    # When the author of a direct post was told that its reader has not seen it.
    """
    ALTER TABLE posts ADD COLUMN unseen_told REAL;
    PRAGMA user_version = 7;
    """,
    # The session a subagent's row belongs to; NULL for a session.
    """
    ALTER TABLE sessions ADD COLUMN parent TEXT;
    PRAGMA user_version = 8;
    """,
    # When a recorded change was undone.
    """
    ALTER TABLE ledger ADD COLUMN undone_at REAL;
    -- Nobody could say so before, so 0 keeps older changes from showing up as open.
    UPDATE ledger SET undone_at = 0 WHERE kind = 'note' AND ts < strftime('%s', 'now') - 86400;
    PRAGMA user_version = 9;
    """,
]


def die(msg: str, code: int = 2) -> None:
    print(f"switchboard: {msg}", file=sys.stderr)
    raise SystemExit(code)


def now() -> float:
    return time.time()


def hhmm(ts: float | None) -> str:
    return time.strftime("%m-%d %H:%M", time.localtime(ts)) if ts else "-"


def minutes(text: str) -> int:
    """argparse type for a duration: `90`, `90m`, `2h`, `1h30m`; bare numbers are minutes."""
    m = re.fullmatch(r"\s*(?:(\d+)\s*h)?\s*(?:(\d+)\s*m?)?\s*", text.lower())
    if not m or not any(m.groups()):
        import argparse

        raise argparse.ArgumentTypeError(f"not a duration: {text!r} (try 90, 90m, 2h, 1h30m)")
    return int(m.group(1) or 0) * 60 + int(m.group(2) or 0)


def ago(ts: float | None) -> str:
    if not ts:
        return "-"
    s = max(0, int(now() - ts))
    if s < 90:
        return f"{s}s ago"
    if s < 5400:
        return f"{s // 60}m ago"
    return f"{s // 3600}h ago"


def connect() -> sqlite3.Connection:
    is_new = not DB_PATH.exists()
    if is_new:
        HOME.mkdir(parents=True, exist_ok=True)
        HOME.chmod(0o700)  # it stores the user's prompts
    db = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA synchronous=NORMAL")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if is_new or version < len(SCHEMA):
        db.execute("PRAGMA journal_mode=WAL")
    if version < len(SCHEMA):
        db.execute("BEGIN IMMEDIATE")
        try:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            for i in range(version, len(SCHEMA)):
                for stmt in SCHEMA[i].split(";"):
                    if stmt.strip():
                        db.execute(stmt)
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return db


# ---------------------------------------------------------------- processes and git


def run(cmd: list[str], timeout: float = 5, cwd: str | None = None) -> str | None:
    import subprocess  # here, not at the top: most hook calls never start a process

    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout if out.returncode == 0 else None


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _proc_ppid_comm(pid: int) -> tuple[int, str] | None:
    if sys.platform.startswith("linux"):
        try:
            stat = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            return None
        lpar = stat.find("(")
        rpar = stat.rfind(")")
        if lpar == -1 or rpar == -1:
            return None
        comm = stat[lpar + 1 : rpar]
        rest = stat[rpar + 2 :].split()
        if len(rest) < 2 or not rest[1].isdigit():
            return None
        return int(rest[1]), comm
    out = run(["ps", "-o", "ppid=,comm=", "-p", str(pid)], timeout=2)
    if not out:
        return None
    ppid, _, comm = out.strip().partition(" ")
    if not ppid.strip().isdigit():
        return None
    return int(ppid), os.path.basename(comm.strip())


def claude_pid() -> int | None:
    env = os.environ.get("CLAUDE_PID")
    if env and env.isdigit():
        return int(env)
    pid = os.getppid()
    for _ in range(8):
        info = _proc_ppid_comm(pid)
        if not info:
            return None
        ppid, comm = info
        if comm == "claude":
            return pid
        if ppid <= 1:
            return None
        pid = ppid
    return None


def git_info(cwd: str | None) -> tuple[str | None, str | None]:
    if not cwd or not os.path.isdir(cwd):
        return None, None
    top = run(["git", "-C", cwd, "rev-parse", "--show-toplevel"], timeout=2)
    branch = run(["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"], timeout=2)
    return (top.strip() if top else None), (branch.strip() if branch else None)


def repo_root(path: str | None) -> str | None:
    """The main checkout of the repo `path` (a checkout or worktree) belongs to. Reads files only: a
    hook calls this for every worktree a session has used, some of them already removed."""
    if not path:
        return None
    try:
        link = Path(path, ".git").read_text()  # a worktree's `.git` is a file naming the main one
    except OSError:
        return path.partition("/.claude/worktrees/")[0]
    return link.partition("gitdir:")[2].strip().partition("/.git/")[0] or path


def claude_registry(pid: int | None) -> dict:
    if not pid:
        return {}
    try:
        data = json.loads((CLAUDE_SESSIONS / f"{pid}.json").read_text())
    except (OSError, ValueError):
        return {}
    return {k: data.get(k) for k in ("name", "status", "sessionId")}


# ---------------------------------------------------------------- adapters


_ADAPTER_CACHE: dict[tuple[Path, str], list] = {}
_ADAPTER_ERRORS: list[str] = []


def load_adapters() -> list:
    wanted = os.environ.get("SWITCHBOARD_ADAPTERS") or ""
    if wanted == "none":
        return []
    key = (ADAPTER_DIR, wanted)
    if key in _ADAPTER_CACHE:
        return _ADAPTER_CACHE[key]
    mods = []
    if ADAPTER_DIR.is_dir():
        for path in sorted(ADAPTER_DIR.glob("*.py")):
            if wanted and path.stem not in wanted.split(","):
                continue
            try:
                spec = importlib.util.spec_from_file_location(f"switchboard_adapter_{path.stem}", path)
                if not spec or not spec.loader:
                    continue
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                mods.append(mod)
            except Exception as exc:
                print(f"switchboard: adapter {path.name} failed to load: {exc}", file=sys.stderr)
                _ADAPTER_ERRORS.append(f"{path} failed to load ({type(exc).__name__}: {exc})")
    _ADAPTER_CACHE[key] = mods
    return mods


def _adapter_applies(adapter, cwd: str) -> bool:
    try:
        return bool(adapter.applies(cwd))
    except Exception:
        return False


def _adapter_classify(adapter, cmd: str) -> str | None:
    try:
        return adapter.classify(cmd)
    except Exception:
        return None


def _adapter_warn(adapter, cmd: str, cwd: str) -> str | None:
    if not hasattr(adapter, "warn"):
        return None
    try:
        return adapter.warn(cmd, cwd)
    except Exception:
        return None


def _adapter_shared_writes(adapter, cmd: str) -> list[str]:
    if not hasattr(adapter, "shared_writes"):
        return []
    try:
        return list(adapter.shared_writes(cmd) or ())
    except Exception:
        return []


def adapter_warning() -> str:
    """Said to the agent, because nothing guards the resource of an adapter that failed to load."""
    load_adapters()
    return "\n".join(f"switchboard: WARNING: adapter {e}. Commands on its resource run WITHOUT a lease check: tell the user."
                   for e in _ADAPTER_ERRORS)


def adapter_for(resource: str):
    return next((a for a in load_adapters() if getattr(a, "RESOURCE", None) == resource), None)


def default_resource() -> str:
    adapters = load_adapters()
    if not adapters:
        example = Path(__file__).resolve().parent / "references" / "example-adapter.py"
        die(f"no working adapter is installed, so nothing knows or guards your dev stack. Copy {example} into {HOME / 'adapters'}/ "
            "(create it) and set its first lines. A lease on any other name works without one: `switchboard lease <name> acquire`")
    if len(adapters) > 1:
        die(f"`stack` needs exactly one adapter; use `switchboard lease <{'|'.join(a.RESOURCE for a in adapters)}> ...`")
    return adapters[0].RESOURCE


# ---------------------------------------------------------------- identity


def _proc_env(pid: int, var: str) -> str | None:
    """`var` in the environment process `pid` was started with; None when unset or unreadable
    (no /proc off Linux)."""
    try:
        data = Path(f"/proc/{pid}/environ").read_bytes()
    except OSError:
        return None
    for item in data.split(b"\0"):
        key, _, value = item.partition(b"=")
        if key == var.encode():
            return value.decode(errors="replace")
    return None


AGENT_TAG = re.compile(r"^export SWITCHBOARD_AGENT=\S+; ")


def my_agent(sid: str) -> tuple[str, str] | None:
    """(agent id, type) when a subagent of session `sid` runs this command. Claude gives a subagent's
    shell its parent's environment, so the pre-tool hook adds this variable to the command."""
    of, _, agent = os.environ.get("SWITCHBOARD_AGENT", "").partition(":")
    agent_id, _, kind = agent.partition(":")
    return (agent_id, kind) if agent_id and of == sid else None  # not ours: inherited by a nested session


def calls_cli(cmd: str) -> bool:
    """Whether `cmd` may run this CLI: its name with a subcommand or a variable after it, looked up, or put
    into a variable. A path or a search that only names it does not count: in auto mode Claude Code refuses a
    command that a hook changed, once."""
    if "switchboard" not in cmd:
        return False
    verbs = "|".join(parser()[1].choices)
    return bool(re.search(rf"""switchboard[\s'",\\]+(?:{verbs})\b"""
                          r"""|(?:bin/|(?<![\w./-]))switchboard['"]?\s+['"]?\$"""
                          r"""|\b(?:command\s+-v|which|type\s+-[pP])\s+switchboard\b"""
                          r"""|(?:=|:-)(?:['"](?:[^'"\n]*\s)?)?(?:\S*bin/)?switchboard['"]?(?=[\s;&|)}]|$)""", cmd))


def kin(a: str, b: str) -> bool:
    """Whether two session ids are the same, or one is a subagent (`<session>/<agent>`) of the other.
    Two subagents of one session are not."""
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def my_session_id() -> str:
    # Each harness exports its session id to the agent's shell commands under its own name, and
    # a nested harness inherits the outer one's too. A pi, dsh or agy id wins over a Claude id
    # (launched from Claude) unless the Claude process itself was started with that same outer
    # id: then Claude is the inner session and the pi/dsh/agy id is the inherited one.
    claude = os.environ.get("CLAUDE_CODE_SESSION_ID")
    for var in ("PI_SESSION_ID", "DSH_SESSION_ID", "ANTIGRAVITY_CONVERSATION_ID"):
        sid = os.environ.get(var)
        if sid:
            pid = claude_pid() if claude else None
            if not (pid and _proc_env(pid, var) == sid):
                return sid
            break
    if claude and (agent := my_agent(claude)):
        return f"{claude}/{agent[0]}"
    return claude or os.environ.get("SWITCHBOARD_SESSION_ID") or user_id()


def user_id() -> str:
    """The person at this machine: what they run in a plain terminal, and the leases sessions take for them."""
    return f"human:{os.environ.get('USER', 'user')}"


def is_user(sid: str) -> bool:
    return sid.startswith("human:")


def harness_of(sid: str) -> str:
    """Which harness runs session `sid`. pi, dsh and agy export it to both hooks and shell
    commands, which tells them apart from an outer Claude whose variables they inherited."""
    if sid == os.environ.get("PI_SESSION_ID"):
        return "pi"
    if sid == os.environ.get("DSH_SESSION_ID"):
        return "dsh"
    if sid == os.environ.get("ANTIGRAVITY_CONVERSATION_ID"):
        return "agy"
    return "claude"


def session_pid(sid: str) -> int | None:
    """The process whose exit ends session `sid`, or None to keep it live PIDLESS_LIVE_SECS after
    it was last seen."""
    harness = harness_of(sid)
    if harness == "pi":
        pid = os.environ.get("PI_PID", "")  # set for hooks only; pi's bash tool does not export it
        return int(pid) if pid.isdigit() else None
    if harness in ("dsh", "agy"):
        return None  # one dsh or Antigravity server process hosts many sessions
    return claude_pid()


def is_live(row: sqlite3.Row) -> bool:
    if row["ended_at"]:
        return False
    if row["pid"]:
        return pid_alive(row["pid"])
    return now() - row["last_seen"] < PIDLESS_LIVE_SECS


def unique_name(db, want: str, sid: str) -> str:
    taken = {r["name"] for r in db.execute("SELECT * FROM sessions WHERE id != ?", (sid,)) if is_live(r)}
    name, n = want, 2
    while name in taken:
        name, n = f"{want}-{n}", n + 1
    return name


def upsert_session(db, sid: str, cwd: str | None, pid: int | None) -> sqlite3.Row:
    parent, _, agent_id = sid.partition("/")
    if agent_id:
        up = db.execute("SELECT * FROM sessions WHERE id = ?", (parent,)).fetchone() or upsert_session(db, parent, cwd, pid)
    repo, branch = git_info(cwd)
    harness = None if sid.startswith("human:") else harness_of(sid)
    reg_name = claude_registry(pid).get("name") if harness == "claude" and not agent_id else None
    t = now()
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()
        if row:
            db.execute(
                "UPDATE sessions SET pid=coalesce(?, pid), cwd=coalesce(?, cwd), repo=coalesce(?, repo),"
                " branch=coalesce(?, branch), last_seen=?, ended_at=NULL, end_reason=NULL WHERE id=?",
                (pid, cwd, repo, branch, t, sid),
            )
        else:
            if sid.startswith("human:"):
                want = f"{sid[6:]}-terminal"
            elif agent_id:
                kind = (my_agent(parent) or ("", ""))[1].rpartition(":")[2] or "agent"
                want = f"{up['name']}/{kind}-{agent_id[:4]}"
            else:
                # pi ids are UUIDv7: the leading chars are a timestamp every session shares.
                tag = sid[-4:] if harness == "pi" else sid[:4]
                want = reg_name or f"{Path(repo or cwd or 'session').name}-{tag}"
            # A new session sees posts from here on; the digest shows it the recent ones.
            cursor = db.execute("SELECT coalesce(max(id), 0) FROM posts").fetchone()[0]
            db.execute(
                "INSERT INTO sessions (id, name, pid, cwd, repo, branch, started_at, last_seen, feed_cursor, harness, parent)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (sid, unique_name(db, want, sid), pid, cwd, repo, branch, t, t, cursor, harness, parent if agent_id else None),
            )
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    return db.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()


def users_row(db) -> sqlite3.Row:
    """The user, as the holder of a lease a session takes for them. That lists no session, unless they use a terminal now."""
    row = db.execute("SELECT * FROM sessions WHERE id = ?", (user_id(),)).fetchone()
    if row and not is_live(row):
        db.execute("UPDATE sessions SET cwd = NULL, repo = NULL, branch = NULL WHERE id = ?", (row["id"],))
    return upsert_session(db, user_id(), None, None)


def me(db) -> sqlite3.Row:
    sid = my_session_id()
    row = db.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()
    if row and not row["ended_at"] and row["cwd"]:
        db.execute("UPDATE sessions SET last_seen=? WHERE id=?", (now(), sid))
        return row
    pid = None if sid.startswith("human:") else session_pid(sid)
    return upsert_session(db, sid, os.getcwd(), pid)


def live_sessions(db) -> list[sqlite3.Row]:
    # The user has a row without a folder when they only hold a lease that a session took for them.
    rows = db.execute("SELECT * FROM sessions WHERE ended_at IS NULL AND cwd IS NOT NULL ORDER BY last_seen DESC").fetchall()
    live = []
    for r in rows:
        if is_live(r):
            live.append(r)
        else:
            db.execute("UPDATE sessions SET ended_at=?, end_reason='process gone' WHERE id=?", (now(), r["id"]))
    return live


def _claude_reg_for(row: sqlite3.Row) -> dict:
    if row["harness"] not in (None, "claude") or row["parent"]:  # the registry names the parent
        return {}
    return claude_registry(row["pid"])


def display_name(row: sqlite3.Row, reg: dict | None = None) -> str:
    if reg is None:
        reg = _claude_reg_for(row)
    if reg.get("name") and reg["name"] != row["name"]:
        return f"{row['name']} (msg: {reg['name']})"
    return row["name"]


def find_session(db, key: str, live: bool = True) -> sqlite3.Row:
    """A session by name, id or id prefix; with live=False also ended ones (live first)."""
    if live:
        live_sessions(db)  # marks sessions whose process is gone as ended
    alive = "ended_at IS NULL AND" if live else ""
    order = "ORDER BY ended_at IS NOT NULL, last_seen DESC"
    row = db.execute(f"SELECT * FROM sessions WHERE {alive} (name = ? OR id = ?) {order}", (key, key)).fetchone()
    if row:
        return row
    rows = db.execute(f"SELECT * FROM sessions WHERE {alive} substr(id, 1, length(?1)) = ?1 AND (parent IS NULL OR instr(?1, '/'))"
                      f" {order}", (key,)).fetchall()
    if len(rows) > 1:
        die(f"{key!r} matches {len(rows)} sessions: " + ", ".join(r["name"] for r in rows[:6]))
    if not rows:
        die(f"no {'live ' if live else ''}session {key!r}; see `switchboard who`, or `switchboard find {key}`")
    return rows[0]


# ---------------------------------------------------------------- activity


def note(db, sid: str, kind: str, value: str | None, once: bool = False) -> bool:
    """Record what a session touched. A worktree or branch is noted when it changes; with `once`
    (PRs, tickets) a value is noted the first time this session touches it."""
    if not value:
        return False
    sql = "SELECT 1 FROM activity WHERE session = ? AND kind = ? AND value = ?" if once else \
        "SELECT 1 FROM (SELECT value FROM activity WHERE session = ? AND kind = ? ORDER BY id DESC LIMIT 1) WHERE value = ?"
    if db.execute(sql, (sid, kind, value)).fetchone():
        return False
    db.execute("INSERT INTO activity (session, ts, kind, value) VALUES (?,?,?,?)", (sid, now(), kind, value))
    return True


def note_refs(db, sid: str, text: str) -> list[str]:
    """Note the PR URLs and ticket ids in `text`; returns the PR URLs new to this session."""
    for t in dict.fromkeys(TICKET.findall(text)):
        note(db, sid, "ticket", t, once=True)
    return [u for u in dict.fromkeys(PR_URL.findall(text)) if note(db, sid, "pr", u, once=True)]


def note_place(db, sid: str, repo: str | None, branch: str | None, agent: bool = False) -> None:
    """Note the worktree and branch (from `git_info`) a session, or with `agent` a subagent of it, is working in."""
    if repo:
        note(db, sid, "worktree", repo)
        note(db, sid, place_kind(agent), f"{Path(repo).name}@{branch}" if branch else None)


def place_kind(agent: bool) -> str:
    return "subagent branch" if agent else "branch"


def note_cwd(db, row: sqlite3.Row, was: sqlite3.Row | None) -> None:
    """Note where the folder of session `row` is, if that changed since `was`, no branch of its own is noted yet
    or the last worktree is gone: a session that edits in a worktree while it sits in the main checkout did not
    go back there."""
    last = latest(db, row["id"], "worktree")
    if (not was or (was["repo"], was["branch"]) != (row["repo"], row["branch"]) or not latest(db, row["id"], "branch")
            or last and not os.path.isdir(last["value"])):
        note_place(db, row["id"], row["repo"], row["branch"])


def set_doing(db, sid: str, text: str | None) -> None:
    db.execute("UPDATE sessions SET doing = ? WHERE id = ?", (text or None, sid))
    note(db, sid, "doing", text)


def latest(db, sid: str, kind: str) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM activity WHERE session = ? AND kind = ? ORDER BY id DESC LIMIT 1",
                      (sid, kind)).fetchone()


def track_tool(db, row: sqlite3.Row, data: dict) -> list[tuple[str, str | None]]:
    """Update what a session is working on from one tool call; returns (feed line, checkout) to post."""
    tool, inp = data.get("tool_name") or "", data.get("tool_input") or {}
    sid, posts, agent = row["id"], [], bool(data.get("agent_id"))
    path = inp.get("file_path") or inp.get("notebook_path")
    if path and tool in ("Edit", "Write", "NotebookEdit"):  # edits into another worktree
        base_cwd = data.get("cwd") or row["cwd"] or os.getcwd()
        resolved = os.path.realpath(os.path.join(base_cwd, path))
        where, place = latest(db, sid, "worktree"), latest(db, sid, place_kind(agent))
        noted = where and place and place["value"].startswith(Path(where["value"]).name + "@")  # not only by the other one
        if not noted or not _under(resolved, os.path.realpath(where["value"])):
            note_place(db, sid, *git_info(os.path.dirname(resolved)), agent)
    if tool != "Bash":
        return posts
    cmd = inp.get("command") or ""
    resp = data.get("tool_response")
    if isinstance(resp, str):
        out = resp
    elif isinstance(resp, dict):
        out = "\n".join(str(resp.get(k) or "") for k in ("stdout", "stderr"))
    else:
        out = ""
    if MOVES.search(cmd):
        started = re.search(r"pr-flow: start ok (\S+)", out)
        note_place(db, sid, *git_info(started.group(1) if started else data.get("cwd")), agent)
    if opens_pr(cmd):
        said = HEREDOC.sub("", cmd)
        opens = re.search(r"\bpr-flow(?:\s+-C\s+(\S+))?[^\n;&|]*\sopen\b|\bpr\s+create\b", said)
        entered = re.findall(r"\bcd\s+([^\s;&|)]+)", said[:opens.start()]) if opens else []
        at = opens and opens[1] or (entered or ["."])[-1]
        path = os.path.join(data.get("cwd") or "", os.path.expanduser(at.strip("'\"")))
        where = latest(db, sid, "worktree")  # for a path it can't read, such as `cd "$W"`
        repo = "$" not in at and checkout_of(path) or (where["value"] if where else row["repo"])
        posts += [(f"opened {u}", repo) for u in note_refs(db, sid, out)]
    return posts


# ---------------------------------------------------------------- feed


def session_names(db) -> dict[str, str]:
    return dict(db.execute("SELECT id, name FROM sessions").fetchall())


def post(db, author: sqlite3.Row, body: str, topic: str | None = None, to: str | None = None,
         reply_to: int | None = None, resource: str | None = None, repo: str | None = None) -> int:
    body = body.strip()
    if not body:
        die("empty post")
    cur = db.execute(
        "INSERT INTO posts (ts, author, author_name, to_session, topic, body, reply_to, repo, resource)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        (now(), author["id"], author["name"], to, topic, body[:POST_MAX_CHARS], reply_to, repo_root(repo), resource),
    )
    return cur.lastrowid


def fmt_post(p: sqlite3.Row, width: int = 300, me_id: str | None = None, names: dict[str, str] | None = None) -> str:
    body = " ".join(p["body"].split())
    if len(body) > width:
        body = body[: width - 1] + f"… (`switchboard feed --id {p['id']}`)"
    tag = f"[{p['topic']}] " if p["topic"] else ""
    if p["to_session"]:
        if me_id and p["to_session"] == me_id:
            to = f" → you #{p['id']}"
        else:
            recip = (names or {}).get(p["to_session"], p["to_session"])
            to = f" → {recip} #{p['id']}"
    else:
        to = ""
    re_ = f" (re #{p['reply_to']})" if p["reply_to"] else ""
    return f"- {hhmm(p['ts'])} {p['author_name']}{to}{re_}: {tag}{body}"


def concerned(db, row: sqlite3.Row, posts: list[sqlite3.Row]) -> list[sqlite3.Row]:
    """The posts that reach session `row`. One sent to it or written by hand always does. One that
    switchboard wrote does when the session touched its ticket or PR, used its resource, or (an
    opened PR) worked in its repo. `feed` shows them all."""
    if all(p["to_session"] or p["topic"] not in AUTO_TOPICS for p in posts):
        return posts
    seen = db.execute("SELECT DISTINCT kind, value FROM activity WHERE session = ?"
                      " AND kind IN ('ticket', 'pr', 'worktree')", (row["id"],)).fetchall()
    refs = {value for kind, value in seen if kind != "worktree"}
    repos = {repo_root(row["repo"])} | {repo_root(value) for kind, value in seen if kind == "worktree"}
    used = {r[0] for r in db.execute("SELECT DISTINCT resource FROM ledger WHERE session = ?1 OR session LIKE ?1 || '/%'"
                                     " UNION SELECT resource FROM queue WHERE session = ?1", (row["id"],))}
    # A ledger entry names a database, and whoever used a leased stack worked on its databases.
    uses_stack = any(a.RESOURCE in used for a in load_adapters())

    def keep(p: sqlite3.Row) -> bool:
        if p["to_session"] or p["topic"] not in AUTO_TOPICS:
            return True
        if refs.intersection(TICKET.findall(p["resource"] or p["body"]) + PR_URL.findall(p["body"])):
            return True
        if p["topic"] == "pr":
            return p["repo"] is None or p["repo"] in repos
        return p["resource"] is None or p["resource"] in used or (p["topic"] == "ledger" and uses_stack)

    return [p for p in posts if keep(p)]


def unseen_lines(db, row: sqlite3.Row) -> list[str]:
    """Direct posts by session `row` that their reader has not seen yet; each is reported once."""
    marks = ",".join("?" * len(AUTO_TOPICS))
    t = now()
    posts = db.execute("SELECT p.id, p.ts, p.to_session FROM posts p JOIN sessions s ON s.id = p.to_session"
                       " WHERE p.author = ? AND p.unseen_told IS NULL AND p.ts BETWEEN ? AND ? AND s.feed_cursor < p.id"
                       f" AND coalesce(p.topic, '') NOT IN ({marks}) ORDER BY p.id",
                       (row["id"], t - 86400, t - UNSEEN_AFTER_SECS, *AUTO_TOPICS)).fetchall()
    out = []
    for p in posts:
        if not db.execute("UPDATE posts SET unseen_told = ? WHERE id = ? AND unseen_told IS NULL", (t, p["id"])).rowcount:
            continue  # a parallel hook of this session said it
        reader = db.execute("SELECT * FROM sessions WHERE id = ?", (p["to_session"],)).fetchone()
        name = _claude_reg_for(reader).get("name")
        what = "that session has ended" if not is_live(reader) else \
            f"wake it with SendMessage to {name!r}" if name else "it sees it at its next prompt"
        out.append(f"switchboard: {reader['name']} has not seen your post #{p['id']} from {ago(p['ts'])}: {what}.")
    return out


def unread(db, row: sqlite3.Row) -> list[sqlite3.Row]:
    """Posts to `row`, and posts to everyone from outside its session. A subagent gets only the first:
    its parent gets the others."""
    everyone = "0" if row["parent"] else "to_session IS NULL AND author != ?2 AND author NOT LIKE ?2 || '/%'"
    return db.execute(f"SELECT * FROM posts WHERE id > ?1 AND (to_session = ?2 OR {everyone}) ORDER BY id",
                      (row["feed_cursor"], row["id"])).fetchall()


# ---------------------------------------------------------------- leases


def lease_row(db, resource: str) -> sqlite3.Row | None:
    return db.execute("SELECT * FROM leases WHERE resource = ?", (resource,)).fetchone()


def holder_live(db, lease: sqlite3.Row | None) -> bool:
    if not lease or lease["expires"] < now():
        return False
    if is_user(lease["holder"]):
        return True
    row = db.execute("SELECT * FROM sessions WHERE id = ?", (lease["holder"],)).fetchone()
    return bool(row) and is_live(row)


def prune_queue(db, resource: str) -> list[sqlite3.Row]:
    out = []
    for q in db.execute("SELECT * FROM queue WHERE resource = ? ORDER BY id", (resource,)).fetchall():
        row = db.execute("SELECT * FROM sessions WHERE id = ?", (q["session"],)).fetchone()
        if row and is_live(row):
            out.append(q)
        else:
            db.execute("DELETE FROM queue WHERE id = ?", (q["id"],))
    return out


def observe(resource: str) -> dict | None:
    adapter = adapter_for(resource)
    if not adapter:
        return None
    try:
        return adapter.probe()
    except Exception as exc:  # a probe failure must never block coordination
        return {"running": None, "summary": f"probe failed: {exc}", "served_from": [], "facts": {}}


def ledger(db, who: sqlite3.Row, kind: str, body: str, resource=None, rollback=None, observed=None) -> int:
    return db.execute(
        "INSERT INTO ledger (ts, session, name, resource, kind, body, rollback, observed) VALUES (?,?,?,?,?,?,?,?)",
        (now(), who["id"], who["name"], resource, kind, body, rollback, json.dumps(observed) if observed else None),
    ).lastrowid


def may_be_in_use(db, lease: sqlite3.Row | None) -> bool:
    """Whether a lapsed lease's holder is still around, so the resource must be probed before it is taken:
    a person may be using the stack while the session that holds it is quiet."""
    if not lease or is_user(lease["holder"]) or not adapter_for(lease["resource"]):
        return False
    holder = db.execute("SELECT * FROM sessions WHERE id = ?", (lease["holder"],)).fetchone()
    return bool(holder) and is_live(holder) and now() - holder["last_seen"] < IN_USE_QUIET_MIN * 60


def in_use(resource: str) -> bool:
    """Whether the resource serves a checkout's code. A probe that can't tell counts as yes."""
    observed = observe(resource) or {"running": False}
    return observed.get("running") is None or bool(observed.get("running") and observed.get("served_from"))


def turn_starts(db, resource: str, lease: sqlite3.Row | None, ahead: list[sqlite3.Row]) -> float:
    """When a free resource may be taken by someone with `ahead` before them in the queue."""
    at = db.execute("SELECT max(ts) FROM ledger WHERE resource = ? AND kind IN ('release', 'kick')", (resource,)).fetchone()[0] or 0
    if lease:
        at = max(at, lease["expires"])
    for q in ahead:
        at = max(at, q["joined_at"]) + TURN_MIN * 60
    return at


def try_acquire(db, resource: str, row: sqlite3.Row, purpose: str | None, ttl_min: int | None,
                step_in: bool = False, user: sqlite3.Row | None = None) -> tuple[bool, str]:
    """Take the lease if it is this session's turn. With `step_in` a session also takes over its subagent's.
    With `user` the lease goes to them: at this session's turn, or straight from this session's own lease."""
    if ttl_min is not None and ttl_min <= 0:
        die("--ttl must be greater than 0")
    taker = user or row
    taker_name = "the user" if is_user(taker["id"]) else taker["name"]
    least = USER_LEASE_MIN if is_user(taker["id"]) else MIN_LEASE_MIN
    probed, reclaim = None, False  # the lapsed lease that was probed; whether it is ours and still in use
    while True:
        db.execute("BEGIN IMMEDIATE")
        try:
            lease = lease_row(db, resource)
            own = bool(lease) and kin(lease["holder"], row["id"])
            passes = own and bool(user) and holder_live(db, lease) and lease["holder"] != row["parent"]
            if user and holder_live(db, lease) and lease["holder"] == user["id"]:
                db.execute("UPDATE leases SET expires = max(expires, ?), purpose = coalesce(?, purpose) WHERE resource = ?",
                           (now() + (ttl_min or least) * 60, purpose, resource))
                lease = lease_row(db, resource)
                db.execute("COMMIT")
                return True, f"already the user's, now until {hhmm(lease['expires'])}: {lease['purpose'] or 'no purpose given'}"
            if holder_live(db, lease) and not passes:
                covered = lease["holder"] == row["parent"]  # it stays the session's: its other subagents use it too
                own = covered or lease["holder"] == row["id"] or own and step_in
                if covered and user:
                    db.execute("COMMIT")
                    return False, f"your session {lease['holder_name']} holds it: it gives it to the user itself"
                if own:  # never shortens it
                    to = (lease["holder"], lease["holder_name"]) if covered else (row["id"], taker_name)
                    db.execute("UPDATE leases SET expires = max(expires, ?), purpose = coalesce(?, purpose), holder = ?,"
                               " holder_name = ? WHERE resource = ?",
                               (now() + (ttl_min or 0) * 60, None if covered else purpose, *to, resource))
                    db.execute("DELETE FROM queue WHERE resource = ? AND session = ?", (resource, row["id"]))
                    was = lease
                    lease = lease_row(db, resource)
                db.execute("COMMIT")
                if own:
                    if covered:
                        return True, (f"your session {lease['holder_name']} holds it until {hhmm(lease['expires'])}, and that covers you: "
                                      "go on, and leave the release to it")
                    moved = f" (taken over from {was['holder_name']}, in the same session)" * (was["holder"] != row["id"])
                    return True, f"already yours until {hhmm(lease['expires'])}{moved}"
                return False, (f"held by {lease['holder_name']} until {hhmm(lease['expires'])} ({lease['purpose'] or 'no purpose'})"
                               + "; ask them if you need it before then" * is_user(lease["holder"]))
            if lease and lease["expires"] > now() and not passes:  # its holder ended: free from now, when that is first seen
                db.execute("UPDATE leases SET expires = ? WHERE resource = ?", (now(), resource))
                lease = lease_row(db, resource)
            key = lease and (lease["holder"], lease["since"], lease["expires"])
            probe_first = not passes and key != probed and may_be_in_use(db, lease)
            queue = prune_queue(db, resource)
            mine = next((q for q in queue if q["session"] in (row["id"], taker["id"])), None)
            ahead = queue[:queue.index(mine)] if mine else queue
            turn = turn_starts(db, resource, lease, ahead)
            if ahead and turn > now() and not (passes or own and (probe_first or reclaim)):
                db.execute("COMMIT")
                where = f"you are #{len(ahead) + 1}" if mine else "you are not queued: `join` first"
                return False, (f"no current lease, but {queue[0]['name']} is first in the queue ({where}; yours at {hhmm(turn)} "
                               "if nobody takes it)")
            if not probe_first:
                planned = mine if mine and mine["session"] == taker["id"] else None  # a session's plan is not the user's
                purpose = purpose or (planned["purpose"] if planned else None)
                minutes = ttl_min or max(planned["est_min"] if planned else 0, least)
                prev = lease
                t = now()
                db.execute("DELETE FROM leases WHERE resource = ?", (resource,))
                db.execute(
                    "INSERT INTO leases (resource, holder, holder_name, purpose, since, expires) VALUES (?,?,?,?,?,?)",
                    (resource, taker["id"], taker_name, purpose, t, t + minutes * 60),
                )
                # The place this turn used up. A session keeps its own when it gives its lease, or the user's turn, to them.
                used = mine["session"] if mine and not passes else taker["id"]
                db.execute("DELETE FROM queue WHERE resource = ? AND session IN (?, ?)", (resource, taker["id"], used))
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        if not probe_first:
            break
        # Probed outside the transaction: it takes seconds, and every session's hooks write to this file.
        used = in_use(resource)
        if used and not own:
            db.execute("UPDATE leases SET expires = ? WHERE resource = ? AND holder = ? AND since = ? AND expires = ?",
                       (now() + IN_USE_EXTEND_MIN * 60, resource, *key))
        else:
            probed, reclaim = key, used
    observed = observe(resource)
    left = last_holder(db, resource)
    note = f"acquired {resource} for {minutes}m{' for the user' * bool(user)}: {purpose or 'no purpose given'}"
    running = (observed or {}).get("running")
    if prev and not kin(prev["holder"], row["id"]) and prev["holder"] != taker["id"]:
        note += f" (took over from {prev['holder_name']}, whose lease had lapsed)"
        if observed and running is not False:
            post(db, row, f"I took {resource}: your lease on it had lapsed, and it may still run what you started. "
                          "Tell me if you need it.", topic="lease", to=prev["holder"].partition("/")[0])
    elif running and left and not kin(left["session"], row["id"]):
        note += f" (adopting what {left['name']} left running)"
        post(db, row, f"I took {resource}, which you left running ({left['body'][:200]}); tell me if you still need it.",
             topic="lease", to=left["session"].partition("/")[0])
    ledger(db, row, "acquire", note, resource, observed=observed)
    post(db, row, note, topic="lease", resource=resource)
    if purpose and not user and not row["doing"]:
        set_doing(db, row["id"], purpose)
    if prev and is_user(prev["holder"]) and not is_user(taker["id"]):
        note += (f"\nThe user had it until {hhmm(prev['expires'])}, and that time is up. You may use it, and you must tell them "
                 "in your reply that you took it.")
    if observed and running is not False:
        note += f"\n{'still running' if running else 'unknown whether it runs'}: {observed.get('summary')}"
    return True, note + recent_changes(db, resource, row)


def last_holder(db, resource: str) -> sqlite3.Row | None:
    """The ledger entry that ended the last lease on `resource` (a release, kick, or the acquire
    of a lease that lapsed), or None when nobody has held it."""
    return db.execute(
        "SELECT * FROM ledger WHERE resource = ? AND kind IN ('acquire', 'release', 'kick') ORDER BY id DESC LIMIT 1",
        (resource,),
    ).fetchone()


# Recorded changes that nobody marked as undone; `--rollback "none needed"` says there is nothing to undo.
IN_PLACE = "kind = 'note' AND undone_at IS NULL AND lower(coalesce(rollback, '')) NOT LIKE 'none needed%'"


def in_place_lines(rows: list[sqlite3.Row]) -> list[str]:
    return [f"#{r['id']} {hhmm(r['ts'])} {r['name']} [{r['resource'] or '-'}] {' '.join(r['body'].split())[:200]}"
            f" | undo: {' '.join((r['rollback'] or 'not recorded').split())[:200]}" for r in rows]


def recent_changes(db, resource: str, row: sqlite3.Row) -> str:
    """The last day's shared-state changes by other sessions, for one that takes an adapter's
    resource: their ledger posts did not reach it if it never used the resource before."""
    if not adapter_for(resource):
        return ""
    rows = db.execute(f"SELECT * FROM (SELECT * FROM ledger WHERE {IN_PLACE} AND resource IS NOT NULL AND session != ?"
                      " AND ts > ? ORDER BY id DESC LIMIT 6) ORDER BY id", (row["id"], now() - 86400)).fetchall()
    more = "\n- more: `switchboard ledger ls --open`" * (len(rows) > 5)
    return ("\nchanged in the last day by others, not marked as undone:" * bool(rows)
            + "".join(f"\n- {x}" for x in in_place_lines(rows[-5:])) + more)


def changes_of(db, sid: str, since: float = 0) -> list[sqlite3.Row]:
    """The changes session `sid` and its subagents recorded from `since` on that nobody marked as undone."""
    return db.execute(f"SELECT * FROM ledger WHERE {IN_PLACE} AND (session = ?1 OR session LIKE ?1 || '/%') AND ts >= ?2 ORDER BY id",
                      (sid, since)).fetchall()


def release_warnings(db, row: sqlite3.Row, resource: str, lease: sqlite3.Row, observed: dict | None) -> list[str]:
    """What this lease changed in shared state that its holder has not accounted for."""
    out = []
    acquired = db.execute(
        "SELECT * FROM ledger WHERE resource = ? AND kind = 'acquire' AND ts >= ? ORDER BY id DESC LIMIT 1",
        (resource, lease["since"] - 5),
    ).fetchone()
    before = json.loads(acquired["observed"]).get("facts", {}) if acquired and acquired["observed"] else {}
    after = (observed or {}).get("facts") or {}
    for key in sorted(k for k in after if "alembic" in k):
        if before.get(key) and after[key] != before[key]:
            out.append(f"{key} changed {before[key]} -> {after[key]} during this lease; restore it or say why it stays")
    rows = db.execute("SELECT kind, resource FROM ledger WHERE (session = ?1 OR session LIKE ?1 || '/%') AND ts >= ?2 AND kind IN ('write', 'note')",
                      (row["id"], lease["since"])).fetchall()
    noted = {r["resource"] for r in rows if r["kind"] == "note"}
    for res in sorted({r["resource"] for r in rows if r["kind"] == "write"} - noted):
        n = sum(1 for r in rows if r["kind"] == "write" and r["resource"] == res)
        out.append(f"{n} write(s) to {res} with no ledger entry: `switchboard ledger add \"…\" --resource {res} --rollback \"…\"`")
    return out


def not_undone(db, row: sqlite3.Row, lease: sqlite3.Row) -> list[str]:
    return [f"not marked as undone: {line}. Undo it and run `switchboard ledger undone <id>`, or leave it for the next session to see."
            for line in in_place_lines(changes_of(db, row["id"], lease["since"]))]


def leftovers(db, row: sqlite3.Row, resource: str, lease: sqlite3.Row, observed: dict | None) -> list[str]:
    """What a session that gives its lease away hears about its own changes."""
    return [f"warning: {w}" for w in release_warnings(db, row, resource, lease, observed)] + not_undone(db, row, lease)


# ---------------------------------------------------------------- reporting


def _under(path: str | None, root: str) -> bool:
    if not path or not root:
        return False
    root_norm = root.rstrip("/")
    if not root_norm:
        return path.startswith("/")
    return path == root_norm or path.startswith(root_norm + "/")


def checkout_of(path: str) -> str | None:
    """The git checkout `path` lies in, symlinks resolved; None outside git."""
    try:
        real = Path(os.path.realpath(path))
    except ValueError:  # a NUL or a broken character: no such path
        return None
    return next((str(p) for p in (real, *real.parents) if os.path.exists(p / ".git")), None)


def note_visits(db, sid: str, command: str, cwd: str) -> None:
    """Note each checkout a Bash command runs in or names, before it runs: it may run for long."""
    bases, tops = [cwd], {checkout_of(cwd) or cwd}
    for word in dict.fromkeys(re.split(r"[\s'\"`;|&()<>=]+", os.path.expandvars(command))[:1000]):
        for path in {os.path.normpath(os.path.join(base, os.path.expanduser(word))) for base in bases}:
            if os.path.isdir(path):
                tops.add(checkout_of(path) or path)
                if path not in bases and len(bases) < 6:  # a `cd` may enter it, and later words start there
                    bases.append(path)
            elif "/" in word:
                tops.add(checkout_of(path))
    for top in sorted(tops - {None}):
        note(db, sid, "visited", top, once=True)


def works_in(db, s: sqlite3.Row, paths: list[str], visits: bool = True) -> bool:
    """Whether session `s` sits in the checkout of one of `paths`, edited there or, with `visits`, ran a command on it."""
    places = [s["cwd"], *(r[0] for r in db.execute("SELECT DISTINCT value FROM activity WHERE session = ?"
                                                   " AND kind IN ('worktree', ?)", (s["id"], "visited" if visits else "worktree")))]
    checkouts = {checkout_of(p) or os.path.realpath(p) for p in paths}
    return any(_under(os.path.realpath(place), c) for place in places if place for c in checkouts)


def is_abandoned(db, resource: str, observed: dict, me_id: str | None) -> bool:
    """Whether what runs is what a session that is gone left behind, as far as session `me_id` can tell.
    Any doubt is a no: agents stop an abandoned resource without asking."""
    served, last = observed.get("served_from") or [], last_holder(db, resource)
    holder = db.execute("SELECT s.* FROM ledger l JOIN sessions s ON s.id = l.session WHERE l.resource = ? AND l.kind = 'acquire'"
                        " ORDER BY l.id DESC LIMIT 1", (resource,)).fetchone()
    lease = lease_row(db, resource)
    if lease and is_user(lease["holder"]):  # their time ran out, which does not say they are gone
        return False
    # Without a pid (a terminal, dsh, agy) nothing shows that the holder is gone.
    if not served or not holder or not holder["pid"] or is_live(holder):
        return False
    # Did it leave this? A lease's end saw what ran; after a lease that lapsed, it must have worked there.
    if last["kind"] == "acquire":
        if not works_in(db, holder, served):
            return False
    elif set(json.loads(last["observed"] or "{}").get("served_from") or []) != set(served):
        return False
    for s in live_sessions(db):
        if s["parent"]:  # its session notes what it does
            continue
        asks = s["id"] == me_id  # it had to look at what runs, so its visits say nothing
        if works_in(db, s, served, visits=not asks):
            return False
        if s["pid"] == holder["pid"]:  # after `/clear` the same process goes on under a new session
            return False
        if not asks and not latest(db, s["id"], "visited"):  # an older version, or a terminal: it may work there unseen
            return False
    return True


def reality_lines(db, resource: str, observed: dict | None, lease: sqlite3.Row | None, me_id: str | None = None) -> list[str]:
    if observed is None:
        return []
    served = observed.get("served_from") or []
    branches = [f"{Path(p).name} is on {b}" for p in served for b in [git_info(p)[1]] if b not in (None, "HEAD")]
    lines = [f"observed: {observed.get('summary', '?')}" + f" ({', '.join(branches)})" * bool(branches)]
    live = holder_live(db, lease)
    if observed.get("running") and not live:
        users = [s["name"] for s in live_sessions(db) if works_in(db, s, served)]
        hint = f"; sessions working there: {', '.join(users)}" if users else ""
        left = last_holder(db, resource)
        if left:
            hint += f"; last held by {left['name']} ({left['kind']} {ago(left['ts'])}: {left['body'][:120]})"
        if is_abandoned(db, resource, observed, me_id):
            lines.append(f"ABANDONED: {resource} runs with no lease, and neither its last holder nor a session that worked there is live{hint}. "
                         "Whoever takes the lease may stop it; post what you stopped.")
        else:
            lines.append(f"MISMATCH: {resource} is running but nobody has a current lease{hint}")
    elif live and served and not is_user(lease["holder"]):  # they may try any checkout
        holder = db.execute("SELECT * FROM sessions WHERE id = ?", (lease["holder"],)).fetchone()
        repo = holder["repo"] if holder else None
        if repo and repo not in served:
            lines.append(f"MISMATCH: lease holder works in {repo}, but the stack serves {', '.join(served)}")
    return lines


def lease_lines(db, resource: str, me_id: str | None = None) -> list[str]:
    lease = lease_row(db, resource)
    live = holder_live(db, lease)
    if live:
        head = f"{resource}: held by {lease['holder_name']} since {hhmm(lease['since'])}, until {hhmm(lease['expires'])} — {lease['purpose'] or 'no purpose'}"
    elif lease:
        head = f"{resource}: free (last lease, {lease['holder_name']}'s, lapsed)"
        if may_be_in_use(db, lease):
            head = f"{resource}: {lease['holder_name']}'s lease lapsed at {hhmm(lease['expires'])}; it stays theirs while it serves a checkout"
    else:
        head = f"{resource}: free"
    lines = [head]
    queue = prune_queue(db, resource)
    if queue:
        start = max(now(), lease["expires"]) if live else now()
        parts = []
        for i, q in enumerate(queue, 1):
            you = " (you)" if q["session"] == me_id else ""
            parts.append(f"{i}. {q['name']}{you} ~{q['est_min']}m, starts ~{hhmm(start)}: {q['purpose'] or ''}".rstrip(": "))
            start += q["est_min"] * 60
        lines.append("queue: " + " | ".join(parts))
    return lines


def user_lease_lines(db) -> list[str]:
    """What the user holds that no adapter reports: no session's line would show it."""
    return [lease_lines(db, r["resource"])[0] for r in db.execute("SELECT * FROM leases ORDER BY resource").fetchall()
            if is_user(r["holder"]) and holder_live(db, r) and not adapter_for(r["resource"])]


def live_holders(db) -> dict[str, str]:
    """session id -> comma-separated resource(s) whose live lease it, or a subagent of it, holds."""
    out: dict[str, list[str]] = {}
    for r in db.execute("SELECT * FROM leases ORDER BY resource"):
        if holder_live(db, r):
            for sid in {r["holder"], r["holder"].partition("/")[0]}:
                out.setdefault(sid, []).append(r["resource"])
    return {k: ", ".join(v) for k, v in out.items()}


def is_quiet(s: sqlite3.Row, holders: dict) -> bool:
    """Folded out of overviews: quiet for IDLE_HIDE_SECS and holding no lease."""
    return now() - s["last_seen"] > IDLE_HIDE_SECS and s["id"] not in holders


def place_of(db, s: sqlite3.Row) -> str:
    """worktree@branch a session last worked in."""
    place = latest(db, s["id"], "branch") or latest(db, s["id"], "subagent branch")
    return place["value"] if place else f"{Path(s['repo'] or s['cwd'] or '?').name}@{s['branch'] or '?'}"


def status_of(db, s: sqlite3.Row) -> str:
    if s["doing"]:
        return f"doing: {s['doing']}"
    asked = latest(db, s["id"], "prompt")
    return f"last ask: {asked['value'][:120]}" if asked else "doing: not set"


def lease_report(db, resource: str, me_id: str) -> list[str]:
    """A resource's lease, queue, and what its adapter observes running."""
    return lease_lines(db, resource, me_id) + reality_lines(db, resource, observe(resource), lease_row(db, resource), me_id)


def digest_text(db, row: sqlite3.Row, probe: bool) -> str:
    lines = [w for w in [adapter_warning()] if w]
    holders = live_holders(db)
    others = [s for s in live_sessions(db) if s["id"] != row["id"] and not s["parent"]]
    active = [s for s in others if not is_quiet(s, holders)]
    if others:
        quiet = f" (+{len(others) - len(active)} quiet for over {IDLE_HIDE_SECS // 3600}h)" if len(active) < len(others) else ""
        lines.append(f"{len(active)} other active session(s){quiet}:")
        for s in active[:8]:
            hold = f", holds {holders[s['id']]}" if s["id"] in holders else ""
            lines.append(f"- {display_name(s)} ({place_of(db, s)}, {ago(s['last_seen'])}{hold}): {status_of(db, s)}")
    for adapter in load_adapters():
        if probe and _adapter_applies(adapter, row["cwd"] or os.getcwd()):
            lines += lease_report(db, adapter.RESOURCE, row["id"])
    lines += user_lease_lines(db)
    recent = db.execute("SELECT * FROM posts WHERE to_session IS NULL ORDER BY id DESC LIMIT 50").fetchall()
    recent = concerned(db, row, recent)[:4]
    if recent:
        lines.append("recent posts:")
        lines += [fmt_post(p, 160, me_id=row["id"]) for p in reversed(recent)]
    if not lines:
        return ""
    head = (f"switchboard: you are {row['name']}. This is a snapshot from {hhmm(now())}: run `switchboard who` before "
            "you tell the user what another session is doing. `switchboard feed" + "|stack status" * bool(load_adapters()) + "` for more.")
    import shutil

    # Claude Code puts a plugin's `bin` on the PATH of the shell it gives the agent, not of its hooks.
    if not shutil.which("switchboard") and not os.environ.get("CLAUDE_PLUGIN_ROOT"):
        head += f" The CLI isn't on PATH here: run it as `python3 {Path(__file__).resolve().parents[2] / 'bin' / 'switchboard'}`."
    return "\n".join([head] + lines)


# ---------------------------------------------------------------- hooks


def hook_out(event: str, context: str) -> None:
    if context:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": context}}))


def deliver(db, row: sqlite3.Row) -> str:
    posts = unread(db, row)
    lines = unseen_lines(db, row)
    if posts and not db.execute("UPDATE sessions SET feed_cursor = ? WHERE id = ? AND feed_cursor = ?",
                                (posts[-1]["id"], row["id"], row["feed_cursor"])).rowcount:
        posts = []  # a parallel hook of this session delivers them
    if posts:
        posts = concerned(db, row, posts)
    if posts:
        direct = [p for p in posts if p["to_session"] == row["id"]]
        broadcast = [p for p in posts if p["to_session"] != row["id"]]
        b_slots = max(0, FEED_MAX_DELIVER - len(direct))
        shown_broadcast = broadcast[-b_slots:] if b_slots else []
        shown = sorted([*direct, *shown_broadcast], key=lambda p: p["id"])
        lines.append(f"switchboard: {len(posts)} new post(s) from other sessions:")
        if len(posts) > len(shown):
            lines.append(f"(… {len(posts) - len(shown)} older: `switchboard feed`)")
        lines += [fmt_post(p, me_id=row["id"]) for p in shown]
        if any(p["to_session"] == row["id"] for p in shown):
            lines.append("(answer one addressed to you with `switchboard reply <id> \"…\"`, without the #)")
    for q in db.execute("SELECT * FROM queue WHERE session = ?", (row["id"],)).fetchall():
        queue = prune_queue(db, q["resource"])
        if queue and queue[0]["session"] == row["id"] and not holder_live(db, lease_row(db, q["resource"])):
            lines.append(f"switchboard: nobody has a current lease on {q['resource']} and you are first in the queue: "
                         f"`switchboard lease {q['resource']} acquire`.")
    t = now()
    for lease in db.execute("SELECT * FROM leases WHERE holder = ? ORDER BY resource", (row["id"],)).fetchall():
        if lease["expires"] < t:
            warned_at = lease["warned_at"]
            if not warned_at or warned_at < lease["expires"] or t - warned_at >= EXPIRED_LEASE_WARN_EVERY_SECS:
                db.execute(
                    "UPDATE leases SET warned_at = ? WHERE resource = ? AND holder = ? AND since = ?",
                    (t, lease["resource"], lease["holder"], lease["since"]),
                )
                lines.append(f"switchboard: your {lease['resource']} lease expired at {hhmm(lease['expires'])}; acquire it again or release it.")
    return "\n".join(lines)


_CD_RE = re.compile(r"""(?:^|[;&|(\n])\s*cd\s+(?:--\s+)?(?:"([^"]+)"|'([^']+)'|([^\s;&|()]+))""")
_GIT_C_RE = re.compile(r"""\bgit\s+-C\s+(?:"([^"]+)"|'([^']+)'|([^\s;&|()]+))""")


def _command_dirs(cmd: str, cwd: str) -> list[str]:
    dirs = [cwd]
    for pattern in (_CD_RE, _GIT_C_RE):
        for m in pattern.finditer(cmd):
            raw = next(g for g in m.groups() if g is not None)
            expanded = os.path.expanduser(raw)
            resolved = os.path.normpath(os.path.join(cwd, expanded))
            if resolved not in dirs:
                dirs.append(resolved)
    return dirs


def takes_lease_first(cmd: str, resource: str) -> bool:
    """Whether `cmd` takes the lease and does the rest only if that worked: `… acquire … && …`."""
    plain = re.sub(r"""'[^']*'|"[^"\\$`]*\"""", "''", cmd.strip())
    return bool(re.match(rf"(?:python3\s+)?(?:\S*/)?switchboard\s+(?:stack|lease\s+{re.escape(resource)})\s+(?:acquire|wait)\b"
                         r"(?!.*\s(?:-h|--help)\b)[^;&|\n$`<>()]*&&(?:(?!\|\|)[^;&\n]|&&|>&\d)+$", plain))


def after_giving(cmd: str, resource: str) -> str:
    """What `cmd` runs after it gave the lease to the user (`acquire --for-user`, or a prefix of the flag), or ""."""
    for m in re.finditer(r"(?:^|[;&|(\n])\s*(?:\w+=\S*\s+)*(?:python3\s+)?(?:\S*/)?switchboard\s+"
                         rf"(?:stack|lease\s+['\"]?{re.escape(resource)}['\"]?)\s+acquire\b"
                         r"""((?:\\[\s\S]|'[^']*'|"(?:\\.|[^"\\])*"|>&\d|[^;&|\n'"\\])*)""", cmd):
        words = re.sub(r"""'[^']*\s[^']*'|"[^"]*\s[^"]*"|['"\\]""", "", m[1])  # a quoted text can name the flag
        if re.search(r"\s--f", words):
            return cmd[m.end():].lstrip(" \t\n;&|")
    return ""


def end_agent(db, child: sqlite3.Row, parent: sqlite3.Row) -> None:
    """A subagent finished: what it still held goes to its session, which is told to release it. When
    another of the session's subagents waits for it, it goes to the queue: the session's lease would let
    all of them in at once."""
    db.execute("BEGIN IMMEDIATE")
    try:
        held = [r["resource"] for r in db.execute("SELECT * FROM leases WHERE holder = ? AND expires > ?", (child["id"], now()))]
        db.execute("DELETE FROM queue WHERE session = ?", (child["id"],))
        awaited = {r["resource"] for r in db.execute("SELECT * FROM queue WHERE session LIKE ? || '/%'", (parent["id"],))}
        for r in awaited:
            db.execute("DELETE FROM leases WHERE holder = ? AND resource = ?", (child["id"], r))
        db.execute("UPDATE leases SET holder = ?, holder_name = ? WHERE holder = ?", (parent["id"], parent["name"], child["id"]))
        db.execute("UPDATE sessions SET ended_at = ?, end_reason = 'finished' WHERE id = ?", (now(), child["id"]))
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise
    for r in held:
        if r in awaited:
            text = f"released {r}: its holder ended (anything it started may still be running)"
            ledger(db, child, "release", text, r)
            post(db, child, text, topic="lease", resource=r)
        else:
            post(db, child, f"I ended while I held {r}. The lease is yours now: release it, or use it.", topic="lease", to=parent["id"])


def overlaps(db, row: sqlite3.Row, since: int) -> list[str]:
    """Other sessions at work on a PR, ticket or worktree that this session touched for the first time
    after activity `since`. Naming it is not enough: they claimed or opened it, say it in their status,
    or work in that worktree."""
    new = db.execute("SELECT kind, value FROM activity a WHERE session = ?1 AND id > ?2 AND kind IN ('pr', 'ticket', 'worktree')"
                     " AND NOT EXISTS (SELECT 1 FROM activity WHERE session = ?1 AND kind = a.kind AND value = a.value AND id <= ?2) ORDER BY id",
                     (row["id"], since)).fetchall()
    new = [n for n in new if n["kind"] != "worktree" or repo_root(n["value"]) != n["value"]]  # many sessions sit in a main checkout
    if not new:
        return []
    import shlex

    out, recent = [], now() - IDLE_HIDE_SECS
    opened = {(r["author"].partition("/")[0], r["body"]) for r in db.execute(
        f"SELECT author, body FROM posts WHERE topic = 'pr' AND body IN ({','.join('?' * len(new))})", [f"opened {n['value']}" for n in new])}
    for s in live_sessions(db):
        if s["last_seen"] < recent or kin(s["id"], row["id"]) or s["parent"]:
            continue
        said = " ".join(r[0] or "" for r in db.execute(
            "SELECT doing FROM sessions WHERE ended_at IS NULL AND (id = ?1 OR parent = ?1) UNION ALL"
            " SELECT resource FROM leases WHERE expires > ?2 AND (holder = ?1 OR holder LIKE ?1 || '/%')", (s["id"], now())))
        def touched(kind, value):
            return db.execute("SELECT max(ts) FROM activity WHERE session = ? AND kind = ? AND value = ?", (s["id"], kind, value)).fetchone()[0]
        shared = []
        for kind, value in new:
            if kind == "worktree":  # it is noted when it changes, so a session's latest one is current
                last = latest(db, s["id"], "worktree")
                sits = s["repo"] == value and not is_user(s["id"])  # a terminal's row only says where it was used
                hit = sits or last and last["value"] == value or (touched(kind, value) or 0) > recent
            elif kind == "ticket":
                hit = re.search(rf"(?<!\w){re.escape(value)}(?!\w)", said)
            else:  # `#7` says little without its repo
                repo, _, number = value.partition("/pull/")
                named = re.search(rf"(?i)(?:#|\bpull/|\bprs?[\s:#-]*){number}(?!\w)", said)
                hit = (s["id"], f"opened {value}") in opened or named and (
                    Path(repo_root(s["repo"]) or "").name == Path(repo).name or touched(kind, value))
            if hit:
                shared.append(f"the worktree {Path(value).name}" if kind == "worktree" else value)
        if shared:
            out.append(f"switchboard: {s['name']} is at work on {', '.join(shared[:4])} too ({status_of(db, s)}; seen {ago(s['last_seen'])}). "
                       f"Before you change it, agree who does what: `switchboard post \"…\" --to {shlex.quote(s['name'])}`.")
    return out[:3]


def finished_agents(db, row: sqlite3.Row, data: dict) -> None:
    """End the subagents this event says are done: one hands back its report, an Agent call returned
    (a subagent can make one too), or the harness reported a background one."""
    result, prompt = data.get("tool_response"), data.get("prompt") or ""
    if data.get("tool_name") == "SubagentHandback" and data.get("agent_id"):
        done = {data["agent_id"]}
    elif data.get("tool_name") in ("Agent", "Task") and isinstance(result, dict) and result.get("status") == "completed":
        done = {result.get("agentId")}
    elif HARNESS_PROMPT.match(prompt):  # a status-less notification is only an event
        done = set(re.findall(r"<task-id>(\w+)</task-id>(?:(?!</task-notification>).)*?<status>", prompt, re.S))
    else:
        return
    for child in db.execute("SELECT * FROM sessions WHERE parent = ? AND ended_at IS NULL", (row["id"],)).fetchall():
        if child["id"].partition("/")[2] in done:
            end_agent(db, child, row)


def gate(db, row: sqlite3.Row, tool: str, tool_input: dict, cwd: str, me_id: str) -> str:
    """Why this command must wait for a lease that `me_id` (the session, or a subagent of it) can't use,
    or "" to let it run. A subagent may use its session's lease, but not a sibling's; the session must
    first take back one that its subagent holds."""
    # A dev container has its own empty state dir, so a lease taken there coordinates nothing.
    if tool != "Bash" or Path("/.dockerenv").exists():
        return ""
    cmd = tool_input.get("command") or ""
    adapters = load_adapters()
    dirs = _command_dirs(cmd, cwd)
    for adapter in adapters:
        what = _adapter_classify(adapter, cmd)
        if not what or not any(_adapter_applies(adapter, d) for d in dirs):
            continue
        lease = lease_row(db, adapter.RESOURCE)
        given = after_giving(cmd, adapter.RESOURCE)
        gives = bool(given) and bool(_adapter_classify(adapter, given))
        if not gives and (holder_live(db, lease) and lease["holder"] in (me_id, row["id"]) or takes_lease_first(cmd, adapter.RESOURCE)):
            continue
        state = lease_lines(db, adapter.RESOURCE)[0].partition(": ")[2]
        # Recorded so misfires can be found and turned into adapter tests.
        ledger(db, row, "deny", f"{what}: {' '.join(cmd.split())[:300]}", adapter.RESOURCE)
        cmd_prefix = "switchboard stack" if len(adapters) == 1 else f"switchboard lease {adapter.RESOURCE}"
        if gives:
            return (f"switchboard: that command {what} the shared {adapter.RESOURCE} after it gives the lease to the user. Make the "
                    "change first, and give it to them when it is ready to try.")
        if holder_live(db, lease) and is_user(lease["holder"]):
            return (
                f"switchboard: that command {what} the shared {adapter.RESOURCE}, and the user is using it (now: {state}). Ask the user "
                f"before you change it. On their yes: `{cmd_prefix} kick --note \"<their words>\"`, `acquire`, make the change, and "
                f"`acquire --for-user` again. When they say they are done: `{cmd_prefix} release --for-user --result \"<their words>\" "
                f"--state \"…\"`. To get a turn after them: `{cmd_prefix} join --est <min> --purpose \"...\"` then "
                f"`{cmd_prefix} wait`. If the command does not change it, the match is a bug in the adapter: tell the user."
            )
        return (
            f"switchboard: that command {what} the shared {adapter.RESOURCE}, whose lease {'this subagent' if me_id != row['id'] else 'this session'} doesn't hold "
            f"(now: {state}). Take it first with `{cmd_prefix} acquire --purpose \"...\"` (`… acquire … && <command>` in one "
            "call works); when it is held or others are queued, "
            f"`{cmd_prefix} join --est <min> --purpose \"...\"` then `{cmd_prefix} wait`. "
            "If the command does not change it, the match is a bug in the adapter: tell the user, and don't take the lease to get past it."
        )
    return ""


def status_nudge(db, row: sqlite3.Row) -> str:
    """A reminder to set `doing` when the session moved to a branch new to it after it was set, or without
    setting it; only once the session has run a while, and at most hourly. One that stays on its first
    branch, or goes back and forth between known ones, gets none: `who` shows its last ask, PR and ticket."""
    t = now()
    if t - row["started_at"] < STATUS_NUDGE_AFTER_SECS or t - (row["nudged_at"] or 0) < STATUS_NUDGE_EVERY_SECS:
        return ""
    branches, moved = db.execute("SELECT count(*), max(ts) FROM (SELECT min(ts) AS ts FROM activity"
                                 " WHERE session = ? AND kind = 'branch' GROUP BY value)", (row["id"],)).fetchone()
    set_at = latest(db, row["id"], "doing")
    if branches < 2 or (row["doing"] and set_at and moved <= set_at["ts"]):
        return ""
    db.execute("UPDATE sessions SET nudged_at = ? WHERE id = ?", (t, row["id"]))
    was = f"still says {row['doing']!r}, set before you moved to your latest branch" if row["doing"] else "is not set"
    return (f"switchboard: your status {was}. Other sessions and the user read it in `switchboard who`; "
            "set one line: `switchboard doing \"<ticket or branch: what you are doing>\"`.")


def cmd_hook(event: str) -> None:
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    sid = data.get("session_id")
    if not sid:
        return
    db = connect()
    # A subagent is not listed as a session. dsh gives one its own session id, which must not
    # get a row; in Claude its session_id is the parent's, served as before.
    if data.get("agent_id") and not db.execute("SELECT 1 FROM sessions WHERE id = ? AND ended_at IS NULL", (sid,)).fetchone():
        return
    cwd = data.get("cwd") or os.getcwd()
    if event == "session-start":
        pid = session_pid(sid)
        # `/clear` starts a new session in the same process; the one it replaced is over.
        for old in db.execute("SELECT * FROM sessions WHERE pid = ? AND id != ? AND coalesce(parent, '') != ? AND ended_at IS NULL",
                              (pid, sid, sid)).fetchall() if pid else ():
            db.execute("UPDATE sessions SET ended_at=?, end_reason='replaced' WHERE id=?", (now(), old["id"]))
            for lease in db.execute("SELECT * FROM leases WHERE holder = ?", (old["id"],)).fetchall():
                db.execute("DELETE FROM leases WHERE resource = ?", (lease["resource"],))
                msg = f"released {lease['resource']}: holder session was replaced (anything it started may still be running)"
                ledger(db, old, "release", msg, lease["resource"])
                post(db, old, msg, topic="lease", resource=lease["resource"])
            db.execute("DELETE FROM queue WHERE session = ?", (old["id"],))
        was = db.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()
        row = upsert_session(db, sid, cwd, pid)
        db.execute("UPDATE sessions SET transcript = coalesce(?, transcript) WHERE id = ?", (data.get("transcript_path"), sid))
        before = db.execute("SELECT coalesce(max(id), 0) FROM activity").fetchone()[0]
        note_cwd(db, row, was)
        env_file = os.environ.get("CLAUDE_ENV_FILE")
        if env_file:
            import shlex

            with open(env_file, "a") as fh:
                fh.write(f"export SWITCHBOARD_SESSION_ID={shlex.quote(sid)}\n")
        hook_out("SessionStart", "\n".join(filter(None, [digest_text(db, row, probe=True), *overlaps(db, row, before)])))
        return
    row = was = db.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()
    if not row or row["ended_at"]:
        row = upsert_session(db, sid, cwd, session_pid(sid))
    elif event == "prompt":
        repo, branch = git_info(cwd)
        db.execute("UPDATE sessions SET last_seen=?, cwd=?, repo=?, branch=? WHERE id=?", (now(), cwd, repo, branch, sid))
    elif now() - row["last_seen"] >= LAST_SEEN_THROTTLE_SECS:
        db.execute("UPDATE sessions SET last_seen=? WHERE id=?", (now(), sid))
    # A subagent has a row of its own once it has run a switchboard command.
    me_id = f"{sid}/{data['agent_id']}" if data.get("agent_id") else sid
    if data.get("tool_name") == "Bash" and isinstance(data.get("tool_input"), dict):  # it may come back with the tag we added
        data["tool_input"]["command"] = AGENT_TAG.sub("", data["tool_input"].get("command") or "")
    actor = db.execute("SELECT * FROM sessions WHERE id = ? AND ended_at IS NULL", (me_id,)).fetchone() or row
    if event == "stop":
        # A direct post that arrived during the turn reaches the session before it goes idle, where
        # nothing else could deliver it; broadcasts wait for the next prompt. Delivery advances the
        # cursor, so the continued turn's own stop does not block again.
        direct = [p for p in unread(db, row) if p["to_session"]]
        # Inside a turn this hook already continued, replies alone wait for the next prompt, so two
        # sessions acknowledging each other's replies can't keep each other running.
        if direct and not (data.get("stop_hook_active") and all(p["reply_to"] for p in direct)):
            delivered = deliver(db, row)
            if delivered:
                reason = delivered + "\nAct on these before you stop; reply only where an answer is needed."
                print(json.dumps({"decision": "block", "reason": reason}))
        return
    extra = []
    before = db.execute("SELECT coalesce(max(id), 0) FROM activity").fetchone()[0]
    if event == "prompt":
        row = db.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()  # repo/branch just refreshed
        prompt = data.get("prompt") or ""
        note_refs(db, sid, prompt)
        note_cwd(db, row, was)
        extra.append(adapter_warning())
        finished_agents(db, row, data)
        if not HARNESS_PROMPT.match(prompt):
            note(db, sid, "prompt", " ".join(prompt.split())[:PROMPT_MAX_CHARS])
        extra.append(status_nudge(db, row))
    command = (data.get("tool_input") or {}).get("command") or "" if data.get("tool_name") == "Bash" else ""
    if event == "pre-tool":
        reason = gate(db, row, data.get("tool_name") or "", data.get("tool_input") or {}, cwd, me_id)
        if reason:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
        elif command:
            note_visits(db, sid, command, cwd)
            # Advisory PreToolUse additionalContext is honored by Claude Code (ignored on pi/dsh).
            notes = [w for a in load_adapters() if _adapter_applies(a, cwd) for w in [_adapter_warn(a, command, cwd)] if w]
            out = {"additionalContext": "\n".join(f"switchboard: {n}" for n in notes)} if notes else {}
            if me_id != sid and harness_of(sid) == "claude" and calls_cli(command):
                tag = re.sub(r"[^\w.:-]", "-", f"{sid}:{data['agent_id']}:{data.get('agent_type') or ''}")
                out["updatedInput"] = {**data["tool_input"], "command": f"export SWITCHBOARD_AGENT={tag}; {command}"}
            if out:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", **out}}))
        return
    if event == "post-tool":
        for text, repo in track_tool(db, row, data):
            post(db, row, text, topic="pr", repo=repo)
        finished_agents(db, row, data)
        # Heartbeat: a holder that keeps working keeps its lease; one that goes quiet lapses
        # MIN_LEASE_MIN later. Never shortens a longer --ttl, never revives an expired lease. A subagent's
        # call also renews its session's leases; the session's call does not renew a subagent's.
        t = now()
        db.execute(
            "UPDATE leases SET expires = ? WHERE holder IN (?, ?) AND expires > ? AND expires < ?",
            (t + MIN_LEASE_MIN * 60, row["id"], me_id, t, t + (MIN_LEASE_MIN - 5) * 60),
        )
        if actor["id"] != sid and t - actor["last_seen"] >= LAST_SEEN_THROTTLE_SECS:
            db.execute("UPDATE sessions SET last_seen = ? WHERE id = ?", (t, me_id))
        if command:
            for res in sorted({r for a in load_adapters() for r in _adapter_shared_writes(a, command)}):
                ledger(db, actor, "write", " ".join(command.split())[:300], res)
                extra.append(f"switchboard: that wrote to the shared {res}. Record what changed and its exact undo: "
                             f"`switchboard ledger add \"…\" --resource {res} --rollback \"…\"`.")
    extra += overlaps(db, row, before)
    # A subagent gets the posts to its own row, never its session's.
    delivered = deliver(db, actor) if actor["id"] == me_id else ""
    hook_out("UserPromptSubmit" if event == "prompt" else "PostToolUse", "\n".join(filter(None, [*extra, delivered])))


# ---------------------------------------------------------------- commands


def cmd_who(args) -> None:
    db = connect()
    me_row = me(db)
    holders = live_holders(db)
    quiet = 0
    live = live_sessions(db)
    for s in live:
        if s["parent"]:
            continue
        if not args.all and s["id"] != me_row["id"] and is_quiet(s, holders):
            quiet += 1
            continue
        reg = _claude_reg_for(s)
        mark = " (you)" if s["id"] == me_row["id"] else ""
        state = f", {reg['status']}" if reg.get("status") else ""
        hold = f", holds {holders[s['id']]}" if s["id"] in holders else ""
        print(f"{display_name(s, reg)}{mark}  {place_of(db, s)}  seen {ago(s['last_seen'])}{state}{hold}")
        print(f"    {status_of(db, s)}")
        refs = [r["value"] for r in (latest(db, s["id"], "pr"), latest(db, s["id"], "ticket")) if r]
        if refs:
            print("    " + "  ".join(refs))
        for c in live:
            if c["parent"] == s["id"] and c["doing"] and (args.all or not is_quiet(c, holders)):
                print(f"    subagent {c['name'].partition('/')[2]}, {ago(c['last_seen'])}: {c['doing']}")
    if quiet:
        print(f"(+{quiet} quiet for over {IDLE_HIDE_SECS // 3600}h: `switchboard who --all`)")
    for adapter in load_adapters():
        print("\n".join(lease_report(db, adapter.RESOURCE, me_row["id"])))
    for line in user_lease_lines(db):
        print(line)


def cmd_show(args) -> None:
    db = connect()
    me_row = me(db)
    live_sessions(db)
    s = find_session(db, args.session, live=False)
    life = f"ended {ago(s['ended_at'])} ({s['end_reason']})" if s["ended_at"] else "live"
    print(f"{s['name']}  {life}  session={s['id']}  pid={s['pid'] or '-'}  started {hhmm(s['started_at'])}")
    print(f"    {place_of(db, s)}  holds {live_holders(db).get(s['id'], 'nothing')}")
    print(f"    doing: {s['doing'] or 'not set'}")
    asked = latest(db, s["id"], "prompt")
    if asked:
        print(f"    last ask ({ago(asked['ts'])}): {asked['value']}")
    print(f"    cwd: {s['cwd'] or '-'}")
    if s["transcript"]:
        print(f"    transcript: {s['transcript']}")
    worked = [r[0] for r in db.execute("SELECT value FROM activity WHERE session = ? AND kind = 'worktree' GROUP BY value"
                                       " ORDER BY max(id) DESC", (s["id"],)) if repo_root(r[0]) != r[0] and os.path.isdir(r[0])]
    for path in worked[:3]:
        print(f"    worktree: {path} ({(git_info(path)[1] or 'branch unknown').replace('HEAD', 'no branch')})")
    for r in db.execute("SELECT DISTINCT body FROM posts WHERE author = ? AND topic = 'pr' ORDER BY id DESC LIMIT 5", (s["id"],)):
        print(f"    {r['body']}")
    for line in in_place_lines(changes_of(db, s["id"])[-5:]):
        print(f"    not marked as undone: {line}")
    history = db.execute("SELECT * FROM (SELECT * FROM activity WHERE session = ? AND (? OR kind != 'prompt') AND kind != 'visited'"
                         " ORDER BY id DESC LIMIT ?) ORDER BY id", (s["id"], args.prompts, args.n)).fetchall()
    if history:
        print("history:")
        for a in history:
            print(f"- {hhmm(a['ts'])} {a['kind']}: {a['value']}")
    posts = db.execute("SELECT * FROM (SELECT * FROM posts WHERE author = ? ORDER BY id DESC LIMIT 5) ORDER BY id",
                       (s["id"],)).fetchall()
    if posts:
        names = session_names(db)
        print("posts:\n" + "\n".join(fmt_post(p, 200, me_id=me_row["id"], names=names) for p in posts))
    entries = db.execute("SELECT * FROM (SELECT * FROM ledger WHERE session = ? ORDER BY id DESC LIMIT 5) ORDER BY id",
                         (s["id"],)).fetchall()
    if entries:
        print("ledger:")
        for r in entries:
            print(f"- {hhmm(r['ts'])} {r['kind']}: {('[' + r['resource'] + '] ') if r['resource'] else ''}{r['body'][:200]}")


def _like_escape(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# Where `find` looks: (label, SQL selecting session id, ts, text where text matches ?).
FIND_SOURCES = (
    ("touched", "SELECT session, ts, kind || ': ' || value FROM activity WHERE kind NOT IN ('prompt', 'visited') AND value LIKE ? ESCAPE '\\'"),
    ("asked", "SELECT session, ts, value FROM activity WHERE kind = 'prompt' AND value LIKE ? ESCAPE '\\'"),
    ("posted", "SELECT author, ts, body FROM posts WHERE body LIKE ? ESCAPE '\\'"),
    ("ledger", "SELECT session, ts, kind || ': ' || body FROM ledger WHERE body LIKE ? ESCAPE '\\'"),
)


def cmd_find(args) -> None:
    """Which sessions touched TERM (a ticket, PR, branch, worktree, file or word), newest first."""
    db = connect()
    me(db)
    live_sessions(db)
    term = " ".join(args.term)
    pattern = f"%{_like_escape(term)}%"
    # A live lease is a claim: who holds TERM now comes before who touched it.
    for lease in db.execute("SELECT * FROM leases WHERE resource LIKE ? ESCAPE '\\' ORDER BY resource", (pattern,)):
        if holder_live(db, lease):
            print(lease_lines(db, lease["resource"])[0])
    hits: dict[str, list] = {}
    for label, sql in FIND_SOURCES:
        for sid, ts, text in db.execute(sql, (pattern,)):
            hits.setdefault(sid, []).append((ts or 0, label, " ".join((text or "").split())))
    if not hits:
        print(f"no session touched {term!r}")
        return
    ranked = sorted(hits.items(), key=lambda kv: -max(h[0] for h in kv[1]))[: args.n]
    for sid, found in ranked:
        s = db.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone()
        name = s["name"] if s else sid
        life = (f"ended {ago(s['ended_at'])}" if s["ended_at"] else "live") if s else "unknown"
        found.sort(reverse=True)
        print(f"{name} ({life}) — {len(found)} hit(s), latest {hhmm(found[0][0])}")
        for ts, label, text in found[:3]:
            print(f"    {hhmm(ts)} {label}: {text[:160]}")
    print("details: `switchboard show <name>`")


def cmd_whoami(args) -> None:
    db = connect()
    row = me(db)
    print(f"{display_name(row)}  session={row['id']}  pid={row['pid'] or '-'}  doing: {row['doing'] or '-'}")


def cmd_doing(args) -> None:
    db = connect()
    row = me(db)
    text = " ".join(args.text).strip()
    set_doing(db, row["id"], text)
    if text and args.announce:
        post(db, row, f"now: {text}", topic="status")
    print(f"{row['name']}: doing {text or '(cleared)'}")


def cmd_name(args) -> None:
    db = connect()
    row = me(db)
    name = unique_name(db, args.new, row["id"])
    if name != args.new:
        die(f"{args.new!r} is taken by a live session")
    db.execute("UPDATE sessions SET name = ? WHERE id = ?", (name, row["id"]))
    print(f"renamed {row['name']} -> {name}")


def cmd_post(args) -> None:
    db = connect()
    row = me(db)
    target = find_session(db, args.to) if args.to else None
    if args.wait is not None and not target:
        die("--wait needs --to: a reply comes from one session")
    pid = post(db, row, " ".join(args.text), args.topic, target["id"] if target else None)
    print(f"posted #{pid}" + (f" to {target['name']}" if target else ""))
    if not target:
        return
    reg = _claude_reg_for(target)
    if target["harness"] in ("pi", "dsh", "agy"):  # no idle state to read, and nothing can wake it
        when = "sees this at its next prompt or tool call, or before its current turn ends"
    elif reg.get("status") == "idle":
        when = "is idle: it sees this at its next prompt"
    else:
        when = "sees this after its current tool call, or before it goes idle"
    wake = f" To wake it now, use SendMessage to {reg['name']!r}." if reg.get("name") else ""
    print(f"{target['name']} {when}.{wake}")
    if args.wait is None:
        return
    deadline = now() + args.wait * 60
    find_reply = "SELECT * FROM posts WHERE id > ? AND reply_to = ? ORDER BY id LIMIT 1"
    while not (reply := db.execute(find_reply, (pid, pid)).fetchone()):
        if now() > deadline:
            print(f"no reply to #{pid} after {args.wait}m; it will reach you as a post if one comes")
            raise SystemExit(3)
        time.sleep(REPLY_POLL_SECS)
    print(fmt_post(reply, POST_MAX_CHARS, me_id=row["id"]))


def cmd_inbox(args) -> None:
    """Print this session's unread posts. With --wait, first block until one addressed to it arrives."""
    db = connect()
    row = me(db)
    if args.wait is not None:
        deadline = now() + args.wait * 60
        while not any(p["to_session"] == row["id"] for p in unread(db, row)):
            if now() > deadline:
                print(f"no post to you after {args.wait}m")
                raise SystemExit(3)
            time.sleep(REPLY_POLL_SECS)
            # Re-read without me(): a background waiter must not keep the session looking active.
            row = db.execute("SELECT * FROM sessions WHERE id = ?", (row["id"],)).fetchone()
    print(deliver(db, row) or "no new posts")


def cmd_reply(args) -> None:
    db = connect()
    row = me(db)
    asked = db.execute("SELECT * FROM posts WHERE id = ?", (args.id,)).fetchone()
    if not asked:
        die(f"no post #{args.id}")
    to = db.execute("SELECT * FROM sessions WHERE id = ?", (asked["author"],)).fetchone()
    if to and to["parent"] and to["ended_at"]:  # a finished subagent: its session reads the answer
        to = db.execute("SELECT * FROM sessions WHERE id = ?", (to["parent"],)).fetchone()
    pid = post(db, row, " ".join(args.text), "reply", to["id"] if to else asked["author"], reply_to=asked["id"])
    print(f"replied #{pid} to {to['name'] if to else asked['author_name']}")


def cmd_feed(args) -> None:
    db = connect()
    row = me(db)
    names = session_names(db)
    if args.id:
        p = db.execute("SELECT * FROM posts WHERE id = ?", (args.id,)).fetchone()
        if not p:
            die(f"no post #{args.id}")
        print(fmt_post(p, POST_MAX_CHARS, me_id=row["id"], names=names))
        return
    posts = db.execute(
        "SELECT * FROM (SELECT * FROM posts WHERE ? OR to_session IS NULL OR to_session = ? OR author = ?"
        " ORDER BY id DESC LIMIT ?) ORDER BY id",
        (args.all, row["id"], row["id"], args.n),
    ).fetchall()
    for p in posts:
        print(fmt_post(p, 1000, me_id=row["id"], names=names))
    # A post to this session that `-n` cut off stays unread, so that a hook delivers it.
    if posts and not any(p["to_session"] and p["id"] < posts[0]["id"] for p in unread(db, row)):
        db.execute("UPDATE sessions SET feed_cursor = max(feed_cursor, ?) WHERE id = ?", (posts[-1]["id"], row["id"]))


def cmd_ledger(args) -> None:
    db = connect()
    row = me(db)
    if args.action == "add":
        entry = ledger(db, row, "note", " ".join(args.text), args.resource, args.rollback)
        if args.resource:
            post(db, row, f"changed {args.resource}: {' '.join(args.text)}", topic="ledger", resource=args.resource)
        print(f"recorded as #{entry}" + (f"; once it is undone: `switchboard ledger undone {entry}`" if args.rollback else ""))
        return
    if args.action == "undone":
        for entry in args.ids:
            if not db.execute("UPDATE ledger SET undone_at = ? WHERE id = ? AND kind = 'note'", (now(), entry)).rowcount:
                die(f"#{entry} is not a recorded change; see `switchboard ledger ls --open`")
        print("marked as undone: " + ", ".join(f"#{e}" for e in args.ids))
        return
    if args.open:
        rows = db.execute(f"SELECT * FROM (SELECT * FROM ledger WHERE {IN_PLACE} AND (?1 IS NULL OR resource = ?1)"
                          " ORDER BY id DESC LIMIT ?2) ORDER BY id", (args.resource, args.n)).fetchall()
        print("\n".join(in_place_lines(rows)) or "no open change")
        return
    rows = db.execute(
        "SELECT * FROM ledger WHERE ? IS NULL OR resource = ? ORDER BY id DESC LIMIT ?",
        (args.resource, args.resource, args.n),
    ).fetchall()
    for r in reversed(rows):
        res = f"[{r['resource']}] " if r["resource"] else ""
        print(f"#{r['id']} {hhmm(r['ts'])} {r['name']} {r['kind']}: {res}{r['body']}")
        if r["rollback"]:
            print(f"      rollback: {r['rollback']}" + f" (undone {hhmm(r['undone_at'])})" * bool(r["undone_at"]))
        if r["observed"] and args.verbose:
            print(f"      observed: {r['observed']}")
        elif r["observed"]:
            facts = json.loads(r["observed"]).get("facts") or {}
            if facts:
                print("      observed: " + ", ".join(f"{k}={v}" for k, v in facts.items()))


def cmd_lease(args) -> None:
    resource = args.resource or default_resource()
    db = connect()
    row = me(db)
    act = args.action
    if act == "status":
        for line in lease_report(db, resource, row["id"]):
            print(line)
        recent = db.execute("SELECT * FROM ledger WHERE resource = ? ORDER BY id DESC LIMIT 3", (resource,)).fetchall()
        if recent:
            print("recent ledger:")
            for r in reversed(recent):
                print(f"- {hhmm(r['ts'])} {r['name']} {r['kind']}: {r['body']}")
        return
    if act == "join":
        db.execute(
            "INSERT INTO queue (resource, session, name, est_min, purpose, joined_at) VALUES (?,?,?,?,?,?)"
            " ON CONFLICT (resource, session) DO UPDATE SET est_min=excluded.est_min, purpose=excluded.purpose",
            (resource, row["id"], row["name"], args.est, args.purpose, now()),
        )
        for line in lease_lines(db, resource, row["id"]):
            print(line)
        return
    if act == "leave":
        db.execute("DELETE FROM queue WHERE resource = ? AND session = ?", (resource, row["id"]))
        print(f"left the {resource} queue")
        return
    if act == "acquire":
        user, left = None, []
        if args.for_user:
            user = users_row(db)
            lease = lease_row(db, resource)
            if holder_live(db, lease) and kin(lease["holder"], row["id"]) and lease["holder"] != user["id"]:  # this ends its lease, as a release does
                left = leftovers(db, row, resource, lease, observe(resource))
        ok, msg = try_acquire(db, resource, row, args.purpose, args.ttl, step_in=True, user=user)
        print(msg)
        if ok:
            for line in left:
                print(line)
        if ok and (user or is_user(row["id"])):
            verb = f"switchboard {'stack' if args.cmd == 'stack' else 'lease ' + resource}"
            print("Only the user uses it until then: no session may change it, and no tool call extends it. Tell them until when. "
                  f"They need longer: `{verb} acquire --for-user --ttl <dur>`. They say they are done: "
                  f"`{verb} release --for-user --result \"<their words>\" --state \"<what is left running>\"`.")
        elif ok:
            print("Each tool call you make keeps it alive; for a longer idle stretch, `renew --ttl 2h`. "
                  "Done: `release --result \"pass: … | fail: …\" --state \"<left running or reset, and the command "
                  "that showed it> | NOT checked\"`.")
        raise SystemExit(0 if ok else 1)
    if act == "wait":
        deadline = now() + args.timeout * 60
        last = ""
        while True:
            # Looked at each time: after `leave`, `/clear` or the end of its session nobody would use what this took.
            if not any(q["session"] == row["id"] for q in prune_queue(db, resource)):
                cur_lease = lease_row(db, resource)
                if not (cur_lease and cur_lease["holder"] in (row["id"], row["parent"]) and holder_live(db, cur_lease)):
                    die(f"stopped waiting: you are not in the {resource} queue any more" if last else
                        f"join the {resource} queue first: `switchboard lease {resource} join --est <min> --purpose ...`")
            ok, msg = try_acquire(db, resource, row, None, None)
            if ok:
                print(msg)
                return
            if msg != last:
                print(f"waiting: {msg}", flush=True)
                last = msg
            if now() > deadline:
                print(f"gave up after {args.timeout}m: {msg}")
                raise SystemExit(3)
            time.sleep(WAIT_POLL_SECS)
    lease = lease_row(db, resource)
    if act == "renew":
        if args.ttl is not None and args.ttl <= 0:
            die("--ttl must be greater than 0")
        mins = args.ttl or (USER_LEASE_MIN if is_user(row["id"]) else MIN_LEASE_MIN)
        t = now()
        new_expires = t + mins * 60
        if lease and args.ttl is None:  # only a length somebody names may shorten it
            new_expires = max(new_expires, lease["expires"])
        db.execute("BEGIN IMMEDIATE")
        try:
            cur = db.execute(
                "UPDATE leases SET expires = ? WHERE resource = ? AND holder = ? AND expires > ?",
                (new_expires, resource, lease["holder"] if lease and kin(lease["holder"], row["id"]) else row["id"], t),
            )
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        if cur.rowcount != 1:
            die(f"you don't hold an active lease on {resource}")
        print(f"renewed {resource} until {hhmm(new_expires)}")
        return
    if act in ("release", "kick"):
        users = bool(lease) and is_user(lease["holder"])
        if act == "release" and args.for_user and not users:
            die(f"the user doesn't hold {resource}")
        if act == "release" and not args.for_user and (not lease or not kin(lease["holder"], row["id"])):
            die(f"you don't hold {resource}" + ": the user does. Only when they say they are done, add `--for-user`, with their words "
                                               "as --result" * (users and holder_live(db, lease)))
        if act == "release" and lease["holder"] == row["parent"]:
            die(f"your session {lease['holder_name']} holds {resource}, and others may use it under that lease: it releases it itself")
        # Only an adapter's resource needs a state: a claim on a ticket leaves nothing running.
        if act == "release" and not (args.state or "").strip() and (args.state is not None or adapter_for(resource)):
            die("--state needs what is left running or was reset, with the command that showed it, or `NOT checked`")
        if act == "kick" and not lease and not prune_queue(db, resource):
            die(f"{resource} has no lease to kick, and nobody is queued: `acquire` it")
        observed = observe(resource)
        text = "the user is done: " * (act == "release" and args.for_user) + args.result if act == "release" else f"kicked {lease['holder_name'] if lease else 'nobody'}, next in turn: {args.note}"
        if act == "release" and args.state:
            text += f" | state: {args.state}"
        warnings = release_warnings(db, row, resource, lease, observed) if act == "release" else []
        db.execute("BEGIN IMMEDIATE")
        try:
            gone = not lease and not lease_row(db, resource) or lease and db.execute(
                "DELETE FROM leases WHERE resource = ? AND holder = ? AND since = ?",
                (resource, lease["holder"], lease["since"]),
            ).rowcount == 1
            if act == "kick" and gone:  # whoever kicks was told to take it: the next turn is theirs, not the queue's
                db.execute("INSERT INTO queue (id, resource, session, name, est_min, purpose, joined_at)"
                           " SELECT min(id) - 1, ?1, ?2, ?3, ?4, NULL, ?5 FROM queue WHERE true"  # ids are shared by all resources
                           " ON CONFLICT (resource, session) DO UPDATE SET id = excluded.id",
                           (resource, row["id"], row["name"], MIN_LEASE_MIN, now()))
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
        if not gone:
            die(f"{resource} lease changed before {act} completed; run `switchboard lease {resource} status`")
        ledger(db, row, act, text, resource, observed=observed)
        facts = (observed or {}).get("facts") or {}
        tail = (" | left: " + ", ".join(f"{k}={v}" for k, v in facts.items())) if facts else ""
        tail += "".join(f" | UNACCOUNTED: {w}" for w in warnings)
        post(db, row, f"{'released' if act == 'release' else 'kicked'} {resource}: {text}{tail}", topic="lease", resource=resource)
        if act == "kick" and lease and lease["holder"] != row["id"]:
            runs = f" It still runs: {observed.get('summary')}." if (observed or {}).get("running") else ""
            post(db, row, f"you no longer hold {resource}: {row['name']} kicked you. Stop using it, stop the servers and "
                          f"background tasks you started for it, and `reply` when that is done. `switchboard lease {resource} "
                          f"join` to get it back. Why: {args.note}.{runs}", topic="lease", to=lease["holder"])
        queue = prune_queue(db, resource)
        if queue and act == "release":
            post(db, row, f"{resource} is free and you are first in the queue: `switchboard lease {resource} acquire`", topic="lease", to=queue[0]["session"])
        print(f"kicked {resource}; it is your turn: `acquire --purpose \"…\"` now, or `leave`" if act == "kick" else
              f"released {resource}" + (f"; next: {queue[0]['name']}" if queue else ""))
        if (observed or {}).get("running"):
            unsaid = act == "release" and (args.state or "").strip(" .").lower() == "not checked"
            print(f"still running: {observed.get('summary')}" + ". Your --state did not say so." * unsaid)
        for w in warnings:
            print(f"warning: {w}")
        if act == "release":
            for line in not_undone(db, row, lease):
                print(line)
        return


def cmd_digest(args) -> None:
    db = connect()
    print(digest_text(db, me(db), probe=True) or "switchboard: nothing to report")


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    # Hooks run on every tool call, so they skip the parser: importing argparse and building
    # every subcommand cost more than the hook's own work.
    if argv[:1] == ["hook"]:
        if len(argv) != 2 or argv[1] not in HOOK_EVENTS:
            die(f"usage: switchboard hook {'|'.join(HOOK_EVENTS)}")
        return cmd_hook(argv[1])
    args = parser()[0].parse_args(argv)
    args.fn(args)


def parser() -> tuple:
    """The CLI's parser, and its subcommands."""
    import argparse

    p = argparse.ArgumentParser(prog="switchboard", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("who", help="overview: active sessions, what each is on, the lease and what is running")
    s.add_argument("--all", action="store_true", help="include sessions quiet for over 6h")
    s.set_defaults(fn=cmd_who)
    s = sub.add_parser("show", help="one session in full: status, history, posts, ledger, transcript path")
    s.add_argument("session", help="name, session id, or id prefix (ended sessions too)")
    s.add_argument("-n", type=int, default=25, help="history entries")
    s.add_argument("--prompts", action="store_true", help="include the user's prompts in the history")
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser("find", help="which sessions touched a ticket, PR, branch, worktree, file or word")
    s.add_argument("term", nargs="+")
    s.add_argument("-n", type=int, default=10, help="sessions to list")
    s.set_defaults(fn=cmd_find)
    sub.add_parser("whoami").set_defaults(fn=cmd_whoami)
    s = sub.add_parser("doing", help="set what you are working on")
    s.add_argument("text", nargs="*")
    s.add_argument("--announce", action="store_true", help="also post it to the feed")
    s.set_defaults(fn=cmd_doing)
    s = sub.add_parser("name", help="rename yourself in switchboard")
    s.add_argument("new")
    s.set_defaults(fn=cmd_name)

    s = sub.add_parser("post", aliases=["send"], help="post an update to the shared feed")
    s.add_argument("text", nargs="+")
    s.add_argument("--to", help="a session name or id prefix: only that session gets it")
    s.add_argument("--topic")
    s.add_argument("--wait", type=minutes, help="with --to: block until it replies (90, 10m); exit 3 at the timeout")
    s.set_defaults(fn=cmd_post)
    s = sub.add_parser("inbox", help="your unread posts; --wait blocks until one addressed to you arrives")
    s.add_argument("--wait", type=minutes, help="block until a post to you arrives (30, 30m); exit 3 at the timeout")
    s.set_defaults(fn=cmd_inbox)
    s = sub.add_parser("reply", help="answer a post; it goes to that post's author only")
    s.add_argument("id", type=int)
    s.add_argument("text", nargs="+")
    s.set_defaults(fn=cmd_reply)
    s = sub.add_parser("feed", help="recent posts")
    s.add_argument("-n", type=int, default=20)
    s.add_argument("--all", action="store_true", help="include posts addressed to other sessions")
    s.add_argument("--id", type=int, help="one post, in full")
    s.set_defaults(fn=cmd_feed)

    s = sub.add_parser("ledger", help="record or list changes to shared state")
    lsub = s.add_subparsers(dest="action", required=True)
    a = lsub.add_parser("add")
    a.add_argument("text", nargs="+")
    a.add_argument("--rollback")
    a.add_argument("--resource")
    a = lsub.add_parser("undone", help="mark recorded changes as undone")
    a.add_argument("ids", nargs="+", type=lambda v: int(v.lstrip("#")), metavar="id")
    a = lsub.add_parser("ls")
    a.add_argument("--open", action="store_true", help="only recorded changes that nobody marked as undone")
    a.add_argument("-n", type=int, default=15)
    a.add_argument("--resource")
    a.add_argument("-v", "--verbose", action="store_true")
    s.set_defaults(fn=cmd_ledger)

    for name in ("stack", "lease"):
        s = sub.add_parser(name, help="the lease of the one installed adapter" if name == "stack" else "a lease on any resource")
        if name == "lease":
            s.add_argument("resource")
        lsub = s.add_subparsers(dest="action", required=True)
        lsub.add_parser("status")
        a = lsub.add_parser("join")
        a.add_argument("--est", "--ttl", "--minutes", dest="est", type=minutes, required=True,
                       help="how long you expect to hold it: 90, 90m, 2h")
        a.add_argument("--purpose", required=True)
        lsub.add_parser("leave")
        a = lsub.add_parser("acquire")
        a.add_argument("--purpose")
        a.add_argument("--ttl", "--minutes", "--est", dest="ttl", type=minutes,
                       help="lease length: 90, 90m, 2h (default max(est, 60m); 2h for the user)")
        a.add_argument("--for-user", action="store_true",
                       help="the user holds it, not you: only when they say they use it, or you hand them something on it to try")
        a = lsub.add_parser("wait")
        a.add_argument("--timeout", type=minutes, default=240, help="90, 2h; exit 3 when reached")
        a = lsub.add_parser("renew")
        a.add_argument("--ttl", "--minutes", "--est", dest="ttl", type=minutes)
        a = lsub.add_parser("release")
        a.add_argument("--result", "--note", "--summary", dest="result", required=True,
                       help="pass: … | fail: … | aborted: …")
        a.add_argument("--state",
                       help="shared state you leave: what is left running or was reset, with the command that "
                            "showed it; or the literal `NOT checked`")
        a.add_argument("--for-user", action="store_true", help="end the user's lease: only when they say they are done")
        a = lsub.add_parser("kick")
        a.add_argument("--note", "--reason", "--result", dest="note", required=True)
        s.set_defaults(fn=cmd_lease, resource=None)

    sub.add_parser("digest", help="the summary a new session sees").set_defaults(fn=cmd_digest)
    return p, sub

