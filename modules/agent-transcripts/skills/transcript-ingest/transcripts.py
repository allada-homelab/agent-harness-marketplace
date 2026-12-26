#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = ["zstandard"]
# ///
"""Export Claude Code, pi and dsh transcripts on-device, then index them.

Export is read-only and incremental: raw session files from host directories and
from docker named volumes used by dev containers are copied under
`<root>/raw/<harness>/<source>/<subdir>/…` with a merged `manifest.json`.

Sources are never mutated: one throwaway `alpine` container reads every volume, mounted
`:ro`. The output root must never be inside a git worktree.

    uv run --script transcripts.py refresh [--dry-run] [--dest DIR]   # export every harness, then ingest
    uv run --script transcripts.py export claude|pi|dsh [--dry-run] [--dest DIR] [--json]
    uv run --script transcripts.py ingest [--dest DIR] [--rebuild]   # 75 = another run holds the lock
    uv run --script transcripts.py annotate [--dest DIR] [--min-sessions N] [--exclude-role R]
    uv run --script transcripts.py fts    [--dest DIR]   # rebuild the full-text index
    uv run --script transcripts.py stats  [--dest DIR]
    uv run --script transcripts.py coverage [--dest DIR]   # 1 = a record shape COVERAGE does not know
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import fnmatch
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import signals  # sibling, stdlib only: the review rules review.py renders with

HARNESSES = ("claude", "pi", "dsh")
DEFAULT_DEST_NAME = "agent-transcripts"

# Harnesses that also run in dev containers: the variable that moves the config directory, its
# default name, the subdirectory with the logs, and the names of volumes whose container is gone.
CONFIG_DIRS = {
    "claude": ("CLAUDE_CONFIG_DIR", ".claude", "projects", ("claude-code-config-*", "*-claude-*")),
    "dsh": ("DSH_HOME", ".dsh", "sessions", ("*deepseek*",)),
}
# What export leaves out, as manifest.json says it.
SKIPPED = {
    "claude": [],
    "pi": ["docker volumes (not scanned in v0.1)", "spill/"],
    "dsh": ["attachments/", "spill/", "session.lock", "query.sqlite", "*.decompressed.jsonl"],
}
DOCKER_LOOKUP_S = 60  # a wedged docker daemon must not hold the hourly run
DOCKER_EXPORT_S = 1800  # a first export streams gigabytes

# ingest diagnostics on stderr: a progress line this often, and a line for any
# single file slower than this, so a long rebuild shows where its time goes.
PROGRESS_EVERY_S = 30.0
SLOW_FILE_S = 2.0


@contextlib.contextmanager
def _timed(step: str):
    t0 = time.monotonic()
    yield
    print(f"timing: {step}={time.monotonic() - t0:.1f}s", file=sys.stderr)


# ---------------------------------------------------------------- destination


def resolve_dest(cli_dest: str | None) -> Path:
    """CLI --dest > $AGENT_TRANSCRIPT_DIR > <cache dir>/agent-transcripts, then guard."""
    if cli_dest:
        dest = Path(cli_dest).expanduser()
    elif os.environ.get("AGENT_TRANSCRIPT_DIR"):
        dest = Path(os.environ["AGENT_TRANSCRIPT_DIR"]).expanduser()
    else:
        cache = os.environ.get("XDG_CACHE_HOME")
        base = Path(cache).expanduser() if cache else Path.home() / ".cache"
        dest = base / DEFAULT_DEST_NAME
    dest = dest.resolve()
    assert_outside_worktree(dest)
    return dest


def assert_outside_worktree(path: Path) -> None:
    """Abort if `path`'s nearest existing ancestor is inside a git worktree."""
    anchor = path
    while not anchor.exists() and anchor != anchor.parent:
        anchor = anchor.parent
    try:
        res = subprocess.run(
            ["git", "-C", str(anchor), "rev-parse", "--is-inside-work-tree"],
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return  # no git → cannot be a worktree
    if res.returncode == 0 and res.stdout.strip() == "true":
        raise SystemExit(
            f"refusing to export into a git worktree: {anchor} "
            "(transcripts must never enter a repo; set $AGENT_TRANSCRIPT_DIR elsewhere)"
        )


# ------------------------------------------------------------------ discovery


def _source(harness: str, subdir: str, origin, name: str = "host", kind: str = "host") -> dict:
    return {"harness": harness, "kind": kind, "name": name, "origin": str(origin),
            "subdir": subdir, "skipped": SKIPPED[harness]}


def _docker_volumes(harnesses: list[str]) -> list[dict]:
    """Volumes mounted at a harness's config directory in any container, running or not, then
    volumes named like one whose container is gone. The names are read last, just before the
    mount: mounting a volume that was deleted meanwhile would create it again, empty."""
    if not harnesses:
        return []
    if shutil.which("docker") is None:
        print("warning: docker not found; exporting host sources only", file=sys.stderr)
        return []

    def output(*args: str, check: bool = True, stderr=None) -> str:
        return subprocess.run(["docker", *args], stdout=subprocess.PIPE, stderr=stderr, text=True,
                              timeout=DOCKER_LOOKUP_S, check=check).stdout

    try:
        ids = output("ps", "-a", "-q").split()
        # A container that is gone by now gives exit 1 and a line on stderr; the others are printed.
        containers = json.loads(output("inspect", *ids, check=False, stderr=subprocess.DEVNULL) or "[]") if ids else []
        names = output("volume", "ls", "--format", "{{.Name}}").split()
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print(f"warning: no docker volumes this time: {e}", file=sys.stderr)
        return []
    found: dict[tuple[str, str], str] = {}  # (harness, volume) -> origin
    for harness in harnesses:
        _, home, _, patterns = CONFIG_DIRS[harness]
        for c in containers:
            for m in c.get("Mounts") or []:
                if m.get("Type") == "volume" and m["Destination"].rstrip("/").endswith(f"/{home}"):
                    found.setdefault((harness, m["Name"]), f"container:{c['Name'].lstrip('/')}")
        for name in names:
            if any(fnmatch.fnmatch(name, p) for p in patterns):
                found.setdefault((harness, name), "volume-sweep")
    return [_source(harness, CONFIG_DIRS[harness][2], origin, name, "volume")
            for (harness, name), origin in found.items() if name in names]


def discover_pi() -> list[dict]:
    """The configured settings session root (when set) and always the default root."""
    base = os.environ.get("PI_CODING_AGENT_DIR")
    agent_dir = Path(base).expanduser() if base else Path.home() / ".pi" / "agent"

    settings_root: Path | None = None
    env_root = os.environ.get("PI_CODING_AGENT_SESSION_DIR")
    if env_root:
        settings_root = Path(env_root).expanduser()
    else:
        settings_file = agent_dir / "settings.json"
        if settings_file.is_file():
            try:
                session_dir = json.loads(settings_file.read_text()).get("sessionDir")
            except (json.JSONDecodeError, OSError) as e:
                print(f"warning: could not read {settings_file} ({e})", file=sys.stderr)
                session_dir = None
            if session_dir:
                settings_root = Path(session_dir).expanduser()

    default_root = agent_dir / "sessions"
    sources = [_source("pi", "settings", settings_root)] if settings_root is not None else []
    if settings_root is None or default_root.resolve() != settings_root.resolve():
        sources.append(_source("pi", "default", default_root))
    return sources


def discover(harnesses) -> list[dict]:
    """Every place these harnesses keep logs: directories of this host, then docker volumes."""
    sources: list[dict] = []
    for harness in harnesses:
        if harness == "pi":
            sources += discover_pi()
            continue
        env, home, subdir, _ = CONFIG_DIRS[harness]
        origin = Path(os.environ.get(env) or f"~/{home}").expanduser() / subdir
        if origin.is_dir():
            sources.append(_source(harness, subdir, origin))
    return sources + _docker_volumes([h for h in harnesses if h in CONFIG_DIRS])


# --------------------------------------------------------------------- export


def _is_safe_member(name: str) -> bool:
    """Reject tar members that would escape the export root (path-traversal CVE class)."""
    parts = Path(name).parts
    return not (Path(name).is_absolute() or ".." in parts)


def should_copy(size: int, mtime: int, dest_path) -> bool:
    """True unless dest exists with identical size and (integer) mtime."""
    try:
        st = os.stat(dest_path)
    except OSError:
        return True
    return size != st.st_size or mtime != int(st.st_mtime)


@contextlib.contextmanager
def _replacing(dest: Path):
    """A temp path in dest's directory that is renamed onto `dest` once the block has filled it:
    ingest never reads a half-copied file, and the suffix keeps it out of `iter_raw_files`."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.tmp")
    try:
        yield tmp
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def _write_member(dest: Path, data: bytes, mtime: int) -> None:
    with _replacing(dest) as tmp:
        tmp.write_bytes(data)
        os.utime(tmp, (mtime, mtime))  # preserve source mtime so incremental skip works


def _skipped_member(harness: str, rel: str) -> bool:
    """Side files that sit beside the logs but are not session data.

    pi's third-party `spill/` payloads and dsh's `session.lock` / `query.sqlite*`
    / `*.decompressed.jsonl` files are not transcripts; copying them only
    bloats the cache and the manifest counts. The ingest ignores them anyway.
    """
    if harness == "pi":
        return rel.startswith("spill/")
    name = rel.rsplit("/", 1)[-1]
    return harness == "dsh" and (
        name == "session.lock" or name.startswith("query.sqlite") or name.endswith(".decompressed.jsonl"))


# A Claude background task writes its output to `<tmp>/claude-<uid>/<project>/<session>/tasks/
# <task>.output`, which a reboot or tmp cleanup deletes; the transcript keeps only the
# notification naming it. Export copies each file a copied log names while it still exists,
# as `task-outputs/<session>/<task>.output`, keeping only the last TASK_OUTPUT_MAX bytes.
TASK_OUTPUTS = "task-outputs"
TASK_OUTPUT_MAX = 64 * 1024
OUTPUT_FILE = re.compile(r"<output-file>([^<]+)</output-file>")  # in a task notification


def _saved_file(name: str, folder: str, depth: int) -> Path | None:
    """`name` when it is an absolute path to a file directly in a `folder` directory, at least
    `depth` parts deep and with no `..`; else None. Guards every path a log names."""
    p = Path(name)
    ok = p.is_absolute() and len(p.parts) >= depth and p.parent.name == folder and ".." not in p.parts
    return p if ok else None


def _task_output_key(name: str) -> Path | None:
    """`<session>/<task>.output` for a Claude task output path, else None (any other path)."""
    p = _saved_file(name, "tasks", 4)
    return Path(p.parent.parent.name, p.name) if p and p.suffix == ".output" else None


def _capped_tail(src: Path) -> bytes:
    """The last TASK_OUTPUT_MAX bytes of `src`, behind a note of how much was cut."""
    size = src.stat().st_size
    with src.open("rb") as fh:
        fh.seek(max(0, size - TASK_OUTPUT_MAX))
        body = fh.read()
    if size > TASK_OUTPUT_MAX:
        body = f"[… first {size - TASK_OUTPUT_MAX:,} bytes cut …]\n".encode() + body
    return body


def _copy_task_outputs(log: Path, old: Path, dest_root: Path) -> int:
    """Copy the task output files `log` names into `task-outputs/`; returns how many. A log only
    grows, so what its `old` copy held is skipped, but for a little before its end: that copy may
    have cut a line mid-tag."""
    scanned = old.stat().st_size if old.exists() else 0
    with log.open("rb") as fh:
        fh.seek(max(0, scanned - 4096) if scanned <= log.stat().st_size else 0)
        text = fh.read().decode(errors="replace")
    copied = 0
    for name in set(OUTPUT_FILE.findall(text)):
        key = _task_output_key(name.strip())
        src = Path(name.strip())
        try:
            if key is None or src.is_symlink() or not src.is_file():
                continue
            mtime, body = int(src.stat().st_mtime), _capped_tail(src)
        except OSError:  # gone by now, or another user's file
            continue
        dest = dest_root / TASK_OUTPUTS / key
        if should_copy(len(body), mtime, dest):
            _write_member(dest, body, mtime)
            copied += 1
    return copied


def _walk(top: Path, errors: list[OSError]):
    """(path, stat) of every file below the folder `top`, not following linked directories. What
    vanishes meanwhile is skipped; any other error goes to `errors` and the walk goes on."""
    def note(e: OSError) -> None:
        if not isinstance(e, (FileNotFoundError, NotADirectoryError)):
            errors.append(e)

    for folder, _, names in os.walk(top, onerror=note):
        for name in names:
            path = f"{folder}/{name}"
            try:
                st = os.stat(path)
            except OSError as e:
                note(e)
                continue
            if stat.S_ISREG(st.st_mode):
                yield path, st


def _changed_files(src: dict, listing, dest_root: Path) -> tuple[Counter, dict[str, Path]]:
    """Compare a source's files, each (path below its subdirectory, size, integer mtime), with
    the cache: the source's totals, and where each new or changed file goes. Logs come last: a
    log without its side files would be indexed without them until it changes again."""
    base = dest_root / "raw" / src["harness"] / src["name"] / src["subdir"]
    counts, todo = Counter(), []
    for rel, size, mtime in listing:
        if _skipped_member(src["harness"], rel):
            continue
        counts["files"] += 1
        counts["bytes"] += size
        counts["newest_mtime"] = max(counts["newest_mtime"], mtime)
        if should_copy(size, mtime, f"{base}/{rel}"):
            todo.append(rel)
        else:
            counts["unchanged"] += 1
    return counts, {rel: base / rel for rel in sorted(todo, key=lambda r: r.endswith(".jsonl"))}


def _export_host(src: dict, dest_root: Path, dry_run: bool) -> Counter:
    """Copy the new and changed files of one directory tree. What cannot be read is reported,
    counted and tried again by the next run; everything else goes on."""
    origin, errors = Path(src["origin"]), []
    cut = len(str(origin)) + 1
    counts, todo = _changed_files(src, ((path[cut:], st.st_size, int(st.st_mtime))
                               for path, st in _walk(origin, errors)), dest_root)
    for rel, dest in todo.items():
        try:
            if not dry_run:
                with _replacing(dest) as tmp:
                    shutil.copy2(origin / rel, tmp)  # copy2 preserves mtime
                    if src["harness"] == "claude" and rel.endswith(".jsonl"):
                        # before the log is in place, so that a killed run scans it again
                        counts["task_outputs"] += _copy_task_outputs(tmp, dest, dest_root)
            counts["copied"] += 1
        except FileNotFoundError:  # deleted since it was listed
            continue
        except OSError as e:
            errors.append(e)
    for e in errors:
        print(f"error: {e}", file=sys.stderr)
    counts["failed"] = len(errors)
    return counts


# What the one container runs, with each volume read-only at /v/<volume> and the log directories as
# arguments: print size, integer mtime and path of every file below them, an empty line, then
# a tar of the files named on stdin. A volume without the directory has no logs, which is normal.
VOLUME_SCRIPT = """cd /v; rc=0
for dir; do
  [ ! -d "$dir" ] || find "$dir" -type f ! -path '*
*' -exec stat -c '%s %Y %n' {} + || rc=1
done
echo
cat >/names
[ ! -s /names ] || tar -cf - -T /names || rc=1
exit $rc"""


def _unpack(stream, wanted: dict[str, tuple[Path, Counter]]) -> None:
    """Write each wanted file of a tar stream to its place; what stays in `wanted` was not copied."""
    with tarfile.open(fileobj=stream, mode="r|") as tar:
        for member in tar:
            if not member.isfile() or member.name not in wanted:
                continue
            dest, counts = wanted[member.name]
            data = tar.extractfile(member).read()
            try:
                _write_member(dest, data, int(member.mtime))
            except OSError as e:  # this file only
                print(f"error: {e}", file=sys.stderr)
                continue
            counts["copied"] += 1
            del wanted[member.name]


def _export_volumes(sources: list[dict], dest_root: Path, dry_run: bool, docker: str) -> list[Counter]:
    """Copy the new and changed files of every volume through one container; one per volume took
    81 s of each hourly run, nearly all of it for volumes without logs (2026-12-25)."""
    names = list(dict.fromkeys(s["name"] for s in sources))
    tops = [f"{s['name']}/{s['subdir']}" for s in sources]
    listing: dict[str, list] = {top: [] for top in tops}
    plans: list[Counter] = []
    wanted: dict[str, tuple[Path, Counter]] = {}  # path in the container -> where it goes
    problem = ""
    with tempfile.TemporaryFile() as err:
        # no log driver: the default one also writes the whole stream to the daemon's disk
        proc = subprocess.Popen(
            [docker, "run", "--rm", "-i", "--network=none", "--log-driver=none",
             *(f"-v={n}:/v/{n}:ro" for n in names), "alpine", "sh", "-c", VOLUME_SCRIPT, "sh", *tops],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err)
        timer = threading.Timer(DOCKER_EXPORT_S, proc.kill)
        timer.start()
        try:
            for line in proc.stdout:
                if line == b"\n":
                    break
                size, mtime, path = os.fsdecode(line[:-1]).split(" ", 2)
                volume, subdir, rel = path.split("/", 2)
                if _is_safe_member(rel):
                    listing[f"{volume}/{subdir}"].append((rel, int(size), int(mtime)))
            else:
                raise EOFError("the container ended before its file list did")
            for src, top in zip(sources, tops):
                counts, todo = _changed_files(src, listing[top], dest_root)
                plans.append(counts)
                if dry_run:
                    counts["copied"] = len(todo)
                else:
                    wanted |= {f"{top}/{rel}": (dest, counts) for rel, dest in todo.items()}
            if wanted:
                proc.stdin.write(b"".join(os.fsencode(path) + b"\n" for path in wanted))
                proc.stdin.close()
                _unpack(proc.stdout, wanted)
        except (OSError, EOFError, ValueError, tarfile.TarError) as e:
            problem = str(e)
        finally:
            with contextlib.suppress(OSError):
                proc.stdin.close()
            proc.stdout.close()
            rc = proc.wait()
            timer.cancel()
        err.seek(0)
        said = err.read().decode(errors="replace").strip()
    if rc or problem:
        print(f"error: docker volumes: exit {rc}: {problem} {said}", file=sys.stderr)
    if not plans and len(sources) > 1 and any(n in said for n in names):
        # A volume that cannot be mounted keeps the container from starting: then each has its own.
        return [counts for s in sources for counts in _export_volumes([s], dest_root, dry_run, docker)]
    for _, counts in wanted.values():
        counts["failed"] += 1
    for top, counts in zip(tops, plans):
        # A folder that find cannot read: "find: <volume>/<subdir>[/...]: Permission denied"
        counts["failed"] = counts["failed"] or int(f" {top}/" in said or f" {top}:" in said)
    return plans or [Counter(failed=1) for _ in sources]


def _load_manifest(dest_root: Path) -> dict:
    path = dest_root / "manifest.json"
    if path.exists():
        try:
            data = json.loads(path.read_text())
            if isinstance(data, dict) and isinstance(data.get("harnesses"), dict):
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return {"exported_at": None, "harnesses": {}}


def export_sources(
    dest_root: Path, sources: list[dict], dry_run: bool, docker: str = "docker"
) -> dict:
    """Copy every source, then merge its row into the manifest (other harnesses untouched). A
    volume without logs has no row and prints nothing."""
    volumes = [s for s in sources if s["kind"] == "volume"]
    hosts = [s for s in sources if s["kind"] == "host"]
    done = list(zip(volumes, _export_volumes(volumes, dest_root, dry_run, docker))) if volumes else []
    done += [(s, _export_host(s, dest_root, dry_run)) for s in hosts]
    manifest = _load_manifest(dest_root)
    for src, n in done:
        keep = src["kind"] == "host" or n["files"] > 0
        if keep or n["failed"]:
            print(f"{src['harness']}/{src['name']}/{src['subdir']} <- {src['origin']}"
                  f" copied={n['copied']} unchanged={n['unchanged']}"
                  + "".join(f" {k}={n[k]}" for k in ("task_outputs", "failed") if n[k])
                  + (" (dry run)" if dry_run else ""), flush=True)
        if keep and not dry_run:
            bucket = manifest["harnesses"].setdefault(src["harness"], {"sources": []})
            rows = [r for r in bucket["sources"] if (r["name"], r["subdir"]) != (src["name"], src["subdir"])
                    and (r["files"] or r["kind"] == "host")]
            rows.append({k: src[k] for k in ("name", "kind", "origin", "subdir", "skipped")}
                        | {k: n[k] for k in ("files", "bytes", "newest_mtime")})
            bucket["sources"] = sorted(rows, key=lambda r: (r["name"], r["subdir"]))
    manifest["exported_at"] = datetime.now(timezone.utc).isoformat()
    manifest["failed"] = sum(n["failed"] for _, n in done)
    return manifest


# --------------------------------------------------------------- ingest: model

# 6: Claude Workflow agents are subagents, and a response's usage counts once.
# 7: a Claude SessionStart hook's additionalContext is a `system` row.
# 8: `raw` is no longer stored; sessions carry a content `fingerprint`.
# 9: the fingerprint hashes parsed fields, so a workflow agent's two logs are one session.
#    dsh session.v4 tool results (message-level toolCallId) get their text and links.
# 10: a record torn mid-file costs only that record, not the whole file.
# 11: text the harness injected as a user turn is a `system` row (native author fields);
#     Claude mid-turn prompts, custom titles and API errors, dsh compaction summaries and
#     interrupts are kept; Claude parents resolve through records that are not indexed.
# 12: a Claude output style's text is a `system` row.
#     A resumed session's shorter prefix copy in another project directory is dropped.
# 13: a subagent starts at its first record of its own, not the parent turns copied into it.
# 14: tool calls carry duration_ms and background, a turn's last message its turn_ms; Claude
#     UserPromptSubmit/PreToolUse/Stop hook context is a `system` row, and a background
#     task's output file (exported to task-outputs/) is appended to its task notification.
# 17: a Claude session a script started, with no message a person wrote, is `scripted`.
# 18: the title Claude gives a session is kept, and so is a mid-turn prompt whose words the
#     user also typed at another time. A session that ends on an API error keeps its model.
PARSER_VERSION = 18

# Migrations keyed on PRAGMA user_version (SQLITE-008). MIGRATIONS[0] is the
# schema as of 0.6.3, idempotent for a database that already has it.
MIGRATIONS: list[list[str]] = [
    [
        "CREATE TABLE IF NOT EXISTS files ("
        " id INTEGER PRIMARY KEY, harness TEXT NOT NULL,"
        " relpath TEXT NOT NULL UNIQUE, size INTEGER NOT NULL,"
        " mtime INTEGER NOT NULL, parser_version INTEGER NOT NULL,"
        " status TEXT NOT NULL, error TEXT, parsed_at TEXT NOT NULL)",
        "CREATE TABLE IF NOT EXISTS sessions ("
        " id INTEGER PRIMARY KEY, harness TEXT NOT NULL, native_id TEXT NOT NULL,"
        " file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,"
        " cwd TEXT, project_key TEXT, kind TEXT NOT NULL, parent_native_id TEXT,"
        " started_at TEXT, ended_at TEXT, model TEXT, title TEXT)",
        "CREATE TABLE IF NOT EXISTS messages ("
        " id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL"
        " REFERENCES sessions(id) ON DELETE CASCADE, ord INTEGER NOT NULL,"
        " native_id TEXT, parent_native_id TEXT, on_main_path INTEGER NOT NULL,"
        " role TEXT NOT NULL, ts TEXT, text TEXT NOT NULL, model TEXT,"
        " stop_reason TEXT, input_tokens INTEGER, output_tokens INTEGER,"
        " raw TEXT NOT NULL, injected INTEGER NOT NULL DEFAULT 0)",
        "CREATE TABLE IF NOT EXISTS tool_calls ("
        " id INTEGER PRIMARY KEY, message_id INTEGER NOT NULL"
        " REFERENCES messages(id) ON DELETE CASCADE, call_id TEXT NOT NULL,"
        " name TEXT, arguments TEXT, result_message_id INTEGER"
        " REFERENCES messages(id) ON DELETE CASCADE, is_error INTEGER)",
        "CREATE INDEX IF NOT EXISTS sessions_file_id ON sessions(file_id)",
        "CREATE INDEX IF NOT EXISTS messages_session_id ON messages(session_id)",
        "CREATE INDEX IF NOT EXISTS tool_calls_message_id ON tool_calls(message_id)",
        "CREATE INDEX IF NOT EXISTS tool_calls_call_id ON tool_calls(call_id)",
        "CREATE INDEX IF NOT EXISTS tool_calls_result_message_id"
        " ON tool_calls(result_message_id)",
        "CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts"
        " USING fts5(text, content='messages', content_rowid='id')",
        "CREATE TRIGGER IF NOT EXISTS messages_fts_ai AFTER INSERT ON messages BEGIN"
        " INSERT INTO messages_fts(rowid, text) VALUES (new.id, new.text); END",
        "CREATE TRIGGER IF NOT EXISTS messages_fts_ad AFTER DELETE ON messages BEGIN"
        " INSERT INTO messages_fts(messages_fts, rowid, text) VALUES"
        " ('delete', old.id, old.text); END",
        "CREATE TRIGGER IF NOT EXISTS messages_fts_au AFTER UPDATE ON messages BEGIN"
        " INSERT INTO messages_fts(messages_fts, rowid, text) VALUES"
        " ('delete', old.id, old.text);"
        " INSERT INTO messages_fts(rowid, text) VALUES (new.id, new.text); END",
    ],
    # v2: denormalized columns + annotate/stats covering indexes. norm_key is
    # populated at insert; a pre-existing database must be rebuilt
    # (`ingest --rebuild`) or annotate() raises its guard.
    [
        "ALTER TABLE messages ADD COLUMN norm_key TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE messages ADD COLUMN harness TEXT NOT NULL DEFAULT ''",
        "ALTER TABLE tool_calls ADD COLUMN harness TEXT NOT NULL DEFAULT ''",
        "CREATE INDEX IF NOT EXISTS messages_norm_session"
        " ON messages(norm_key, session_id)",
        "CREATE INDEX IF NOT EXISTS messages_role ON messages(role)",
        "CREATE INDEX IF NOT EXISTS messages_injected ON messages(injected)",
        "CREATE INDEX IF NOT EXISTS messages_harness ON messages(harness)",
        "CREATE INDEX IF NOT EXISTS tool_calls_harness ON tool_calls(harness)",
    ],
    # v3: prompt-cache token counts. Every harness reports input_tokens exclusive
    # of the cache; PARSER_VERSION 5 re-parses old rows so these fill in place.
    [
        "ALTER TABLE messages ADD COLUMN cache_read_tokens INTEGER",
        "ALTER TABLE messages ADD COLUMN cache_write_tokens INTEGER",
    ],
    # v4: what a generation was built with (schema_version, parser_version,
    # built_at); a mismatch makes the next ingest a full build.
    [
        "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    ],
    # v5: the original record is no longer copied into the index (the raw cache
    # holds it); the duplicate check compares a per-session fingerprint instead.
    [
        "ALTER TABLE messages DROP COLUMN raw",
        "ALTER TABLE sessions ADD COLUMN fingerprint TEXT NOT NULL DEFAULT ''",
        "CREATE INDEX sessions_harness_native ON sessions(harness, native_id)",
    ],
    # v6: per-row FTS triggers made a large insert crawl; `fts` builds the index in
    # one pass and an incremental ingest updates it in one batch (meta fts_max_id).
    [
        "DROP TRIGGER messages_fts_ai",
        "DROP TRIGGER messages_fts_ad",
        "DROP TRIGGER messages_fts_au",
    ],
    # v7: what `review.py queue` needs per main session, stored once by ingest so the
    # queue reads one row per session instead of every message (see _update_signals).
    [
        "CREATE TABLE session_signals ("
        " session_id INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,"
        " signals_version INTEGER NOT NULL, message_count INTEGER NOT NULL,"
        " ends_on_user INTEGER NOT NULL, correction TEXT)",
    ],
    # v8: how long each tool call and each turn took (PARSER_VERSION 14 fills them).
    [
        "ALTER TABLE tool_calls ADD COLUMN duration_ms INTEGER",
        "ALTER TABLE tool_calls ADD COLUMN background INTEGER NOT NULL DEFAULT 0",
        "ALTER TABLE messages ADD COLUMN turn_ms INTEGER",
    ],
    # v9: what happened beside the conversation (API requests, PR links, hook runs, …).
    [
        "CREATE TABLE events ("
        " id INTEGER PRIMARY KEY, session_id INTEGER NOT NULL"
        " REFERENCES sessions(id) ON DELETE CASCADE, ts TEXT, kind TEXT NOT NULL,"
        " name TEXT, value TEXT, duration_ms INTEGER)",
        "CREATE INDEX events_session_id ON events(session_id)",
        "CREATE INDEX events_kind ON events(kind)",
    ],
    # v10: the tool call that spawned a subagent, from Claude's `<agent>.meta.json`.
    [
        "ALTER TABLE sessions ADD COLUMN parent_call_id TEXT",
    ],
    # v11: sessions.kind can be `scripted`; no table changes. Copies of the module older than
    # PARSER_VERSION 17 compare parser versions for equality, so without a newer schema to
    # refuse they would re-parse the whole index back.
    [],
]


def _migrate(conn: sqlite3.Connection) -> None:
    """Apply pending MIGRATIONS steps; each step and its version bump commit together."""
    while True:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError(
                f"transcripts.db is at schema {version}, newer than this code"
            )
        if version == len(MIGRATIONS):
            return
        conn.execute("BEGIN IMMEDIATE")
        try:
            for statement in MIGRATIONS[version]:
                conn.execute(statement)
            conn.execute(f"PRAGMA user_version = {version + 1:d}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    id             INTEGER PRIMARY KEY,
    harness        TEXT NOT NULL,
    relpath        TEXT NOT NULL UNIQUE,
    size           INTEGER NOT NULL,
    mtime          INTEGER NOT NULL,
    parser_version INTEGER NOT NULL,
    status         TEXT NOT NULL,
    error          TEXT,
    parsed_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    id               INTEGER PRIMARY KEY,
    harness          TEXT NOT NULL,
    native_id        TEXT NOT NULL,
    file_id          INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    cwd              TEXT,
    project_key      TEXT,
    kind             TEXT NOT NULL,
    parent_native_id TEXT,
    started_at       TEXT,
    ended_at         TEXT,
    model            TEXT,
    title            TEXT,
    fingerprint      TEXT NOT NULL DEFAULT '',
    parent_call_id   TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id               INTEGER PRIMARY KEY,
    session_id       INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ord              INTEGER NOT NULL,
    native_id        TEXT,
    parent_native_id TEXT,
    on_main_path     INTEGER NOT NULL,
    role             TEXT NOT NULL,
    ts               TEXT,
    text             TEXT NOT NULL,
    model            TEXT,
    stop_reason      TEXT,
    input_tokens     INTEGER,
    output_tokens    INTEGER,
    injected         INTEGER NOT NULL DEFAULT 0,
    norm_key         TEXT NOT NULL DEFAULT '',
    harness          TEXT NOT NULL DEFAULT '',
    cache_read_tokens  INTEGER,
    cache_write_tokens INTEGER,
    turn_ms            INTEGER
);
CREATE TABLE IF NOT EXISTS tool_calls (
    id                INTEGER PRIMARY KEY,
    message_id        INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    call_id           TEXT NOT NULL,
    name              TEXT,
    arguments         TEXT,
    result_message_id INTEGER REFERENCES messages(id) ON DELETE CASCADE,
    is_error          INTEGER,
    harness           TEXT NOT NULL DEFAULT '',
    duration_ms       INTEGER,
    background        INTEGER NOT NULL DEFAULT 0
);
-- Result linking and cascade deletes look rows up by these; without them each
-- UPDATE scans the table and a large file inserts in minutes instead of seconds.
CREATE INDEX IF NOT EXISTS sessions_file_id ON sessions(file_id);
CREATE INDEX IF NOT EXISTS sessions_harness_native ON sessions(harness, native_id);
CREATE INDEX IF NOT EXISTS messages_session_id ON messages(session_id);
CREATE INDEX IF NOT EXISTS tool_calls_message_id ON tool_calls(message_id);
CREATE INDEX IF NOT EXISTS tool_calls_call_id ON tool_calls(call_id);
CREATE INDEX IF NOT EXISTS tool_calls_result_message_id ON tool_calls(result_message_id);
-- annotate groups by (norm_key, session_id) and stats counts by harness; these
-- covering indexes keep both off the big text column.
CREATE INDEX IF NOT EXISTS messages_norm_session ON messages(norm_key, session_id);
CREATE INDEX IF NOT EXISTS messages_role ON messages(role);
CREATE INDEX IF NOT EXISTS messages_injected ON messages(injected);
CREATE INDEX IF NOT EXISTS messages_harness ON messages(harness);
CREATE INDEX IF NOT EXISTS tool_calls_harness ON tool_calls(harness);
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts
    USING fts5(text, content='messages', content_rowid='id');
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS session_signals (
    session_id      INTEGER PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    signals_version INTEGER NOT NULL,
    message_count   INTEGER NOT NULL,
    ends_on_user    INTEGER NOT NULL,
    correction      TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY,
    session_id  INTEGER NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ts          TEXT,
    kind        TEXT NOT NULL,
    name        TEXT,
    value       TEXT,
    duration_ms INTEGER
);
CREATE INDEX IF NOT EXISTS events_session_id ON events(session_id);
CREATE INDEX IF NOT EXISTS events_kind ON events(kind);
"""


@dataclass
class ToolCall:
    call_id: str
    name: str
    arguments: str  # JSON text
    started_at: str | None = None  # when the harness started it, if it says; else its message's ts
    ended_at: str | None = None  # a background task's completion; else its result's ts
    background: bool = False
    duration_ms: int | None = None  # set by _finalize


@dataclass
class Message:
    ord: int
    native_id: str | None
    parent_native_id: str | None
    on_main_path: bool
    role: str  # user | assistant | tool_result | system
    ts: str | None
    text: str
    model: str | None
    stop_reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    injected: bool = False
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    turn_ms: int | None = None  # on a turn's last message: the harness's own turn duration
    tool_calls: list[ToolCall] = field(default_factory=list)  # assistant only
    results: list[tuple[str, bool]] = field(default_factory=list)  # tool_result only


@dataclass
class Session:
    native_id: str
    cwd: str | None = None
    project_key: str | None = None
    kind: str = "main"  # main | subagent | scripted
    parent_native_id: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    model: str | None = None
    title: str | None = None
    fingerprint: str = ""
    parent_call_id: str | None = None  # the tool call that spawned this subagent, when known


@dataclass
class Event:
    """Something the harness recorded beside the conversation; `EVENT_KINDS` says what
    `name`, `value` and `duration_ms` hold for each kind."""
    ts: str | None
    kind: str
    name: str | None = None
    value: str | None = None
    duration_ms: int | None = None


EVENT_KINDS = {
    "api_request": "claude: name = querySource, value = the requested model",
    "permission_mode": "claude: value = the mode, one event per change",
    "pr_link": "claude: name = owner/repo, value = the PR URL, once per PR",
    "stop_hook": "claude: name = Claude's own hook label (`command hook N`), duration_ms",
    "model_fallback": "claude: name = the original model, value = the fallback model",
    "api_error": "claude api_error / dsh llm/retry: name = status or code, value = message",
    "approval": "dsh: name = the tool, value = the outcome (NULL if never decided),"
                " duration_ms = asked to decided",
}


@dataclass
class ParsedFile:
    session: Session
    messages: list[Message]
    shapes: Counter  # record/block shape -> count, for COVERAGE
    events: list[Event] = field(default_factory=list)


def open_db(dest_root: Path) -> sqlite3.Connection:
    """Open the live index (`transcripts.db`, a symlink to the current generation)."""
    return _connect(dest_root / "transcripts.db")


def _connect(db_path: Path) -> sqlite3.Connection:
    """Open a database, migrate it to the current schema, and set per-connection pragmas.

    The pragmas (SQLITE-001..004, 012) are per-connection and do not persist in
    the file, so every connection sets them. WAL and the migration steps come
    first: the old schema was created without a user_version, so _migrate also
    builds a fresh database (MIGRATIONS[0] then [1]).
    """
    conn = sqlite3.connect(db_path, timeout=5.0)
    # WAL is a property of the file and persists, but the returned mode must be
    # checked: SQLite silently keeps the old mode where WAL can't work.
    mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
    if mode != "wal":
        conn.close()
        raise RuntimeError(f"transcripts.db journal_mode is {mode!r}, not 'wal'")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA cache_size=-65536")
    conn.execute("PRAGMA temp_store=MEMORY")
    _migrate(conn)
    # The documented first-open call; 0x10000 checks every table, and running it
    # after a migration also covers the schema change's new indexes.
    conn.execute("PRAGMA optimize = 0x10002")
    return conn


def _is_remote_control_copy(path: Path) -> bool:
    """Claude Remote Control mirrors a session into `<id>/remote-control/<id>.jsonl` beside
    the main `<id>.jsonl`; every record in it is also in the main log, so indexing it would
    make a second main session with the same id. Its `subagents/` are not copies."""
    return path.parent.name == "remote-control" and path.parent.parent.name == path.stem


_DSH_LOG_NAME = re.compile(r"session(?:\.v(\d+))?\.jsonl\.zstd")


def iter_raw_files(dest_root: Path) -> list[tuple[str, Path]]:
    """Every raw transcript file under the cache root, as (harness, path), sorted."""
    raw = dest_root / "raw"
    found: list[tuple[str, Path]] = []
    for harness, pattern in (
        ("claude", "*/**/*.jsonl"),
        ("pi", "*/**/*.jsonl"),
    ):
        found += [(harness, p) for p in (raw / harness).glob(pattern)
                  if p.is_file() and not _is_remote_control_copy(p)]
    # Each dsh format upgrade rewrites a session's whole history into a new
    # session.vN.jsonl.zstd beside the older logs; only the newest is indexed.
    newest: dict[Path, tuple[int, Path]] = {}
    for p in (raw / "dsh").glob("*/sessions/*/*/session*.jsonl.zstd"):
        if not p.is_file():
            continue
        m = _DSH_LOG_NAME.fullmatch(p.name)
        if m is None:
            raise ValueError(f"unknown dsh session log name: {p}")
        version = int(m.group(1) or 0)  # the legacy session.jsonl.zstd is version 0
        if p.parent not in newest or version > newest[p.parent][0]:
            newest[p.parent] = (version, p)
    found += [("dsh", p) for _, p in newest.values()]
    return sorted(found, key=lambda row: (row[0], str(row[1])))


def to_iso(ms: int) -> str:
    """Epoch milliseconds -> `YYYY-MM-DDTHH:MM:SS.mmmZ` (the stored timestamp shape)."""
    dt = datetime.fromtimestamp(ms / 1000, timezone.utc)
    return f"{dt:%Y-%m-%dT%H:%M:%S}.{dt.microsecond // 1000:03d}Z"


# ------------------------------------------------------------- ingest: parsers


def _blocks_text(content) -> str:
    """Text blocks only, joined by newlines. A plain string is one block."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(
        b.get("text") or ""
        for b in content
        if isinstance(b, dict) and b.get("type") == "text"
    )


def _mark_main_path(messages: list[Message]) -> None:
    """Walk from the last record up via parent ids; every id visited is on the path."""
    if not messages:
        return
    by_id = {m.native_id: m for m in messages if m.native_id}
    seen: set[str] = set()  # a self-referencing parent id must not loop forever
    cur: Message | None = messages[-1]
    while cur is not None and cur.native_id not in seen:
        cur.on_main_path = True
        if cur.native_id:
            seen.add(cur.native_id)
        cur = by_id.get(cur.parent_native_id) if cur.parent_native_id else None


def _ms_between(start: str | None, end: str | None) -> int | None:
    """Milliseconds from one stored timestamp to another; None when either is missing or bad."""
    try:
        delta = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    except (TypeError, ValueError):
        return None
    ms = round(delta.total_seconds() * 1000)
    return ms if ms >= 0 else None


QUEUED_COPY_MS = 10 * 60 * 1000  # the copies seen came within about 6 minutes (2026-12-25)


def _same_moment(a: str | None, b: str | None) -> bool:
    """Whether two records may hold one prompt, by their time; a missing time does not rule it out."""
    apart = _ms_between(*sorted((a or "", b or "")))
    return apart is None or apart <= QUEUED_COPY_MS


def _set_durations(messages: list[Message]) -> None:
    """Each call runs from its start (the harness's own start record, else its message) to its
    end (a background task's completion, else its result; the last result naming it wins)."""
    result_ts = {cid: m.ts for m in messages for cid, _ in m.results}
    for m in messages:
        for c in m.tool_calls:
            end = c.ended_at or (None if c.background else result_ts.get(c.call_id))
            c.duration_ms = _ms_between(c.started_at or m.ts, end)


def _finalize(session: Session, messages: list[Message], shapes: Counter,
              events: list[Event]) -> ParsedFile:
    """Session span, model, fingerprint and call durations derive from the messages."""
    _set_durations(messages)
    for m in messages:
        m.injected = m.injected or m.role == "system"  # annotate keeps exactly these
    if messages:
        # Parsed fields, not the raw lines: Claude logs a workflow agent twice, and
        # the copies differ only in per-line metadata (version, entrypoint, usage).
        ends = [(m.native_id, m.role, m.ts, m.text) for m in (messages[0], messages[-1])]
        evidence = json.dumps([len(messages), ends])
        session.fingerprint = hashlib.sha256(evidence.encode()).hexdigest()
    stamps = [m.ts for m in messages if m.ts]
    # Claude copies the parent's opening turns into a subagent's log as injected rows.
    own = [m.ts for m in messages if m.ts and not (session.kind == "subagent" and m.injected)]
    session.started_at = (own or stamps or [None])[0]
    session.ended_at = stamps[-1] if stamps else None
    models = [m.model for m in messages if m.role == "assistant" and m.model]
    # Claude logs an API error as an assistant message of the model `<synthetic>`.
    answered = [m for m in models if m != "<synthetic>"]
    session.model = (answered or models or [None])[-1]
    return ParsedFile(session=session, messages=messages, shapes=shapes, events=events)


def _json_lines(path: Path) -> list[str]:
    """Non-empty lines split on newline only — never str.splitlines(), which also
    breaks on U+2028 and friends that appear inside JSON strings. A final line that
    is not valid JSON is a write torn by a crash and is dropped, as for dsh.

    A torn write mid-file (the disk filled, so a record landed without its tail or
    newline) leaves the next append glued to the fragment on one line. The fragment
    is dropped and the intact record after it kept, with a `torn:` warning, so one
    lost record never costs the whole session."""
    lines = [line for line in path.read_text().split("\n") if line.strip()]
    if lines:
        try:
            json.loads(lines[-1])
        except json.JSONDecodeError:
            lines.pop()
    kept = []
    for n, line in enumerate(lines, 1):
        try:
            json.loads(line)
            kept.append(line)
            continue
        except json.JSONDecodeError:
            pass
        rest = None
        for i in range(1, len(line)):
            if line[i] != "{":
                continue
            try:
                json.loads(line[i:])
            except json.JSONDecodeError:
                continue
            rest = line[i:]
            break
        print(f"torn: {path} line {n}: dropped a {len(line) - len(rest or '')}-char"
              f" fragment{', kept the record after it' if rest else ''}", file=sys.stderr)
        if rest:
            kept.append(rest)
    return kept


# Hooks whose additionalContext is indexed. A strict allowlist: PostToolUse context can repeat
# the whole tool output, and a hook's raw stdout/stderr is never indexed.
_HOOK_CONTEXT_EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse")


HOOK_CONTEXT = " hook additional context: "  # `<hook name> hook additional context: <text>`


def _hook_contexts(att) -> list[tuple[tuple, str]]:
    """(dedupe key, row text) for each additionalContext an allowlisted hook injected.

    SessionStart text is the row as it is, once per session (each resume repeats it). Other
    events fire per prompt or per call, so their text keeps Claude's own label
    (`PreToolUse:Bash hook additional context: …`) and is kept once per firing: the same
    firing is often written twice, as `hook_success` stdout and `hook_additional_context`."""
    if not isinstance(att, dict) or att.get("hookEvent") not in _HOOK_CONTEXT_EVENTS:
        return []
    event = att["hookEvent"]
    texts = _context_strings(att)
    if event == "SessionStart":
        return [((None, t), t) for t in texts]
    label = att.get("hookName") or event
    return [((att.get("toolUseID"), t), f"{label}{HOOK_CONTEXT}{t}") for t in texts]


def _context_strings(att: dict) -> list[str]:
    """The additionalContext strings of one hook attachment."""
    found: list = []
    if att.get("type") == "hook_success":
        try:
            out = json.loads(att.get("stdout") or "")
        except (json.JSONDecodeError, TypeError):
            return []
        hso = out.get("hookSpecificOutput") if isinstance(out, dict) else None
        if isinstance(hso, dict):
            found = [hso.get("additionalContext")]
    elif att.get("type") == "hook_additional_context":
        # content is a list of strings (one per hook); a lone string is one entry
        for value in (att.get("additionalContext"), att.get("content")):
            found += value if isinstance(value, list) else [value]
    return [s for s in found if isinstance(s, str) and s.strip()]


def _output_style_text(att) -> list[str]:
    """The output style the agent was told to follow, as one row: its text is a prompt
    that shapes every reply, so a reader judging those replies needs to see it."""
    if not isinstance(att, dict) or att.get("type") != "output_style_instructions":
        return []
    style = att.get("style") or {}
    prompt = style.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        return []
    return [f"Output style: {style.get('name') or '?'}\n\n{prompt}"]


def _claude_injected(kind, text: str) -> bool:
    """A user turn the harness wrote, by its native author: `origin.kind` is set on
    records since late 2026, and a task notification is injected whatever the version."""
    return kind not in (None, "human") or text.lstrip().startswith("<task-notification>")


def _block_shapes(shapes: Counter, blocks) -> None:
    """Count each content block's type, and a tool result's inner block types, for COVERAGE."""
    for b in blocks if isinstance(blocks, list) else []:
        if not isinstance(b, dict):
            continue
        btype = b.get("type")
        shapes[f"block:{btype}"] += 1
        if btype in ("tool_result", "tool-result"):
            inner = b.get("content")
            for ib in inner if isinstance(inner, list) else [inner]:
                kind = ib.get("type") if isinstance(ib, dict) else "str" if isinstance(ib, str) else None
                if kind:
                    shapes[f"block:{btype}>{kind}"] += 1


def _nearest_emitted(parent: str | None, emitted, parent_of: dict[str, str | None]) -> str | None:
    """`parent` or its nearest ancestor that is an indexed message, else None."""
    seen = set()
    while parent and parent not in emitted and parent not in seen:
        seen.add(parent)  # a corrupt file's cycle must not hang the parse
        parent = parent_of.get(parent)
    return parent if parent in emitted else None


def _resolve_parents(messages: list[Message], parent_of: dict[str, str | None]) -> None:
    """Point each message's parent at its nearest indexed ancestor: the record in between
    (a hook attachment, a model change) is not a message, and the tree walk would stop there."""
    emitted = {m.native_id for m in messages if m.native_id}
    for m in messages:
        parent = _nearest_emitted(m.parent_native_id, emitted, parent_of)
        if parent is not None:
            m.parent_native_id = parent


def _injected_row(rec: dict, ord_: int, text: str) -> Message:
    """A `system` row for text the harness injected from a non-message record."""
    return Message(
        ord=ord_, native_id=rec.get("uuid"), parent_native_id=rec.get("parentUuid"),
        on_main_path=False, role="system", ts=rec.get("timestamp"), text=text, model=None,
        stop_reason=None, input_tokens=None, output_tokens=None, injected=True,
    )


_NOTIFY_TOOL_USE = re.compile(r"<tool-use-id>([^<]+)</tool-use-id>")


def _is_notification(m: Message) -> bool:
    """A task notification is an injected row; not every one opens with the tag."""
    return m.role == "system" and "<task-notification>" in m.text


def _claude_call_times(messages: list[Message], call_started: dict[str, str]) -> None:
    """Start times from `call-started`; a background call ends at the task notification that
    names it."""
    calls = {c.call_id: c for m in messages for c in m.tool_calls}
    for c in calls.values():
        c.started_at = call_started.get(c.call_id)
    for m in messages:
        tool_use = _NOTIFY_TOOL_USE.search(m.text) if _is_notification(m) else None
        call = calls.get(tool_use.group(1).strip()) if tool_use else None
        if call is not None:
            call.background, call.ended_at = True, m.ts


def _append_task_outputs(messages: list[Message], root: Path) -> None:
    """Append to each task notification the output file export kept for it, if any."""
    for m in messages:
        out = OUTPUT_FILE.search(m.text) if _is_notification(m) else None
        key = _task_output_key(out.group(1).strip()) if out else None
        kept = root / TASK_OUTPUTS / key if key else None
        if kept is not None and kept.is_file():
            m.text += f"\n\n<task-output>\n{kept.read_text(errors='replace')}\n</task-output>"


# Claude keeps a 2 KB preview of an oversized tool result in the log and the whole text in
# `<project>/<session>/tool-results/<id>.txt` beside it, which export copies with the log.
PERSISTED = re.compile(r"<persisted-output>.*?Full output saved to: (\S+)", re.S)
FULL_OUTPUT = "full-output"


def _persisted_key(name: str) -> Path | None:
    """`<project>/<session>/tool-results/<file>` for a Claude persisted-output path, else None."""
    p = _saved_file(name, "tool-results", 5)
    return Path(*p.parts[-4:]) if p else None


def _append_persisted_outputs(messages: list[Message], projects: Path) -> None:
    """Append to each result Claude cut to a preview the full text kept beside the log."""
    for m in messages:
        found = (PERSISTED.search(m.text)
                 if m.role == "tool_result" and "<persisted-output>" in m.text else None)
        key = _persisted_key(found.group(1)) if found else None
        kept = projects / key if key else None
        if kept is not None and kept.is_file() and not kept.is_symlink():
            text = _capped_tail(kept).decode(errors="replace")
            m.text += f"\n\n<{FULL_OUTPUT}>\n{text}\n</{FULL_OUTPUT}>"


def _claude_event(rec: dict, rtype, sub) -> list[Event]:
    """The `events` rows one Claude record holds (see EVENT_KINDS)."""
    ts = rec.get("timestamp")
    if rtype == "api-request":
        return [Event(ts, "api_request", rec.get("querySource"),
                      (rec.get("params") or {}).get("model"))]
    if rtype == "permission-mode":
        return [Event(ts, "permission_mode", value=rec.get("permissionMode"))]
    if rtype == "pr-link" and rec.get("prUrl"):
        return [Event(ts, "pr_link", rec.get("prRepository"), rec["prUrl"])]
    if rtype == "system" and sub == "stop_hook_summary":
        return [Event(ts, "stop_hook", h.get("command"), duration_ms=h.get("durationMs"))
                for h in rec.get("hookInfos") or [] if isinstance(h, dict)]
    if rtype == "system" and sub == "model_fallback":
        return [Event(ts, "model_fallback", rec.get("originalModel"), rec.get("fallbackModel"))]
    if rtype == "system" and sub == "api_error":
        err = rec.get("error") if isinstance(rec.get("error"), dict) else {}
        code = err.get("status") or (err.get("connection") or {}).get("code")
        return [Event(ts, "api_error", str(code) if code else None,
                      err.get("formatted") or err.get("message"))]
    return []


def parse_claude(path: Path, relpath: str) -> ParsedFile:
    """One JSONL per session; `<session>/subagents/**/<name>.jsonl` are its subagents
    (Workflow agents sit at `subagents/workflows/<run>/agent-<id>.jsonl`)."""
    parts = Path(relpath).parts
    project_key = None
    if "projects" in parts and parts.index("projects") + 1 < len(parts):
        project_key = parts[parts.index("projects") + 1]
    # The file name is the session id for a main session and the agent id for a subagent.
    session = Session(native_id=path.stem, project_key=project_key)
    if "subagents" in parts:
        session.kind = "subagent"
        # The session that owns `subagents/` is the directory just above it.
        idx = len(parts) - 1 - parts[::-1].index("subagents")
        session.parent_native_id = parts[idx - 1]
        # Claude writes `<agent>.meta.json` beside the log, naming the Agent call that spawned it.
        meta = path.with_name(path.stem + ".meta.json")
        try:
            data = json.loads(meta.read_text())
        except (OSError, ValueError):
            data = None  # older logs have none; review falls back to matching the brief
        if isinstance(data, dict):
            session.parent_call_id = data.get("toolUseId")

    messages: list[Message] = []
    shapes: Counter = Counter()
    rows_by_response: dict[str, list[Message]] = {}
    contexts_seen: set[tuple] = set()  # (firing, text): hook_success and hook_additional_context repeat it
    call_started: dict[str, str] = {}  # tool_use id -> the harness's own start time
    turn_ends: list[tuple[str | None, int]] = []  # (parent uuid, durationMs) per turn_duration
    # Every record's parent, indexed or not: a message's parent is often a hook attachment
    # or a system line, and the tree must be walked through those to reach the next message.
    parent_of: dict[str, str | None] = {}
    queued: list[Message] = []  # mid-turn prompts; dropped below when a user record repeats one
    turns: list[tuple[str, str | None]] = []  # (text, timestamp) of each ordinary user record
    custom_title = None
    events: list[Event] = []
    events_seen: set[tuple] = set()
    entrypoint, typed = "", False  # what started the session; whether a person wrote in it
    mode = None  # the permission mode in effect
    last_ts = None  # a permission-mode record carries no timestamp: it takes the last one seen
    for line in _json_lines(path):
        rec = json.loads(line)
        rtype = rec.get("type")
        att = rec.get("attachment") if rtype == "attachment" else None
        sub = (att or {}).get("type") if rtype == "attachment" else rec.get("subtype") if rtype == "system" else None
        shapes[f"rec:{rtype}/{sub}" if sub else f"rec:{rtype}"] += 1
        if rec.get("uuid"):
            parent_of[rec["uuid"]] = rec.get("parentUuid")
        last_ts = rec.get("timestamp") or last_ts
        entrypoint = entrypoint or rec.get("entrypoint") or ""
        for ev in _claude_event(rec, rtype, sub):
            # A resumed log repeats records: a mode is kept once per change, a PR once, and any
            # other event once per record (its id or uuid) and name.
            if ev.kind == "permission_mode":
                if ev.value == mode:
                    continue
                mode, ev.ts = ev.value, last_ts
            else:
                key = (ev.kind, ev.value if ev.kind == "pr_link" else (rec.get("id") or rec.get("uuid"), ev.name))
                if key in events_seen:
                    continue
                events_seen.add(key)
            events.append(ev)
        if rtype == "ai-title":
            session.title = rec.get("aiTitle") or session.title
            continue
        if rtype == "custom-title":
            custom_title = rec.get("customTitle") or custom_title
            continue
        if rtype == "call-started":
            if rec.get("toolUseId") and rec.get("timestamp"):
                call_started.setdefault(rec["toolUseId"], rec["timestamp"])
            continue
        if rtype == "system" and sub == "turn_duration":
            if isinstance(rec.get("durationMs"), int):
                turn_ends.append((rec.get("parentUuid"), rec["durationMs"]))
            continue
        if rtype == "system" and sub == "stop_hook_summary":
            for text in rec.get("hookAdditionalContext") or []:
                if isinstance(text, str) and text.strip() and (rec.get("uuid"), text) not in contexts_seen:
                    contexts_seen.add((rec.get("uuid"), text))
                    messages.append(_injected_row(rec, len(messages), f"Stop{HOOK_CONTEXT}{text}"))
            continue
        if rtype == "attachment" and isinstance(att, dict) and att.get("type") == "queued_command":
            # Typed (or delivered) while the agent was working: no user record of its own.
            text = _blocks_text(att.get("prompt"))
            if text.strip():
                author = (att.get("origin") or {}).get("kind")
                typed = typed or author == "human"
                injected = _claude_injected(author, text)
                queued.append(Message(
                    ord=len(messages), native_id=rec.get("uuid"),
                    parent_native_id=rec.get("parentUuid"), on_main_path=False,
                    role="system" if injected else "user", ts=rec.get("timestamp"), text=text,
                    model=None, stop_reason=None, input_tokens=None, output_tokens=None,
                ))
                messages.append(queued[-1])
            continue
        if rtype == "attachment":
            for key, text in _hook_contexts(att) + [((None, t), t) for t in _output_style_text(att)]:
                if key in contexts_seen:
                    continue
                contexts_seen.add(key)
                messages.append(_injected_row(rec, len(messages), text))
            continue
        if rtype not in ("user", "assistant"):
            continue  # system, mode, attachment, … carry no conversation
        msg = rec.get("message") or {}
        content = msg.get("content")
        blocks = content if isinstance(content, list) else []
        _block_shapes(shapes, blocks)
        calls: list[ToolCall] = []
        results: list[tuple[str, bool]] = []
        result_texts: list[str] = []
        for b in blocks:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                inp = b.get("input")
                calls.append(
                    ToolCall(
                        call_id=b.get("id") or "",
                        name=b.get("name") or "",
                        arguments=json.dumps(inp, sort_keys=True),
                        background=isinstance(inp, dict) and inp.get("run_in_background") is True,
                    )
                )
            elif b.get("type") == "tool_result":
                results.append((b.get("tool_use_id") or "", bool(b.get("is_error"))))
                # content is a plain string or text blocks; `<tool_use_error>…` is text too
                result_texts.append(_blocks_text(b.get("content")))
        if session.cwd is None:
            session.cwd = rec.get("cwd")
        is_result = rtype == "user" and bool(results)
        usage = msg.get("usage") or {}
        text = (
            # sibling text blocks sit beside the tool_result; keep both
            "\n".join(t for t in (_blocks_text(content), *result_texts) if t)
            if is_result
            else _blocks_text(content)
        )
        role = "tool_result" if is_result else rtype
        author = (rec.get("origin") or {}).get("kind")
        typed = typed or author == "human"
        injected = role == "user" and (
            bool(rec.get("isMeta")) or bool(rec.get("isCompactSummary"))
            or _claude_injected(author, text)
        )
        if role == "user" and not injected:
            turns.append((text.strip(), rec.get("timestamp")))
        messages.append(
            Message(
                ord=len(messages),
                native_id=rec.get("uuid"),
                parent_native_id=rec.get("parentUuid"),
                on_main_path=False,
                role="system" if injected else role,
                ts=rec.get("timestamp"),
                text=text,
                model=msg.get("model"),
                stop_reason=(
                    f"api_error:{rec.get('error') or 'unknown'}"
                    if rec.get("isApiErrorMessage") else msg.get("stop_reason")
                ),
                input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"),
                cache_read_tokens=usage.get("cache_read_input_tokens"),
                cache_write_tokens=usage.get("cache_creation_input_tokens"),
                tool_calls=calls,
                results=results,
            )
        )
        if msg.get("id"):
            rows_by_response.setdefault(msg["id"], []).append(messages[-1])
    # A row per content block repeats its response's usage (early rows may hold partial
    # streaming counts): store each field's max once, on the response's last row.
    for rows in rows_by_response.values():
        for f in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens"):
            seen = [getattr(r, f) for r in rows if getattr(r, f) is not None]
            for r in rows:
                setattr(r, f, None)
            setattr(rows[-1], f, max(seen) if seen else None)
    # Some versions also write a queued prompt as an ordinary user record, alone or with a
    # wrapper before or after it: keep that one. Not a substring anywhere — a compaction
    # summary quotes every earlier prompt. Not at any time either: "yes" is said again and again.
    dupes = set()
    for q in queued:
        text = q.text.strip()
        if any((t.startswith(text) or t.endswith(text)) and _same_moment(q.ts, ts)
               for t, ts in turns):
            dupes.add(id(q))
    messages = [m for m in messages if id(m) not in dupes]
    for i, m in enumerate(messages):
        m.ord = i
    _resolve_parents(messages, parent_of)
    _claude_call_times(messages, call_started)
    if path.as_posix().endswith("/" + relpath):  # relpath is the file's path under the export root
        root = path.parents[len(parts) - 1]
        _append_task_outputs(messages, root)
        if "projects" in parts:
            _append_persisted_outputs(messages, root.joinpath(*parts[:parts.index("projects") + 1]))
    # A turn ends on its last conversation message, not on a hook row written after it.
    said = {m.native_id: m for m in messages if m.native_id and m.role != "system"}
    for parent, ms in turn_ends:
        last = said.get(_nearest_emitted(parent, said, parent_of))
        if last is not None:
            last.turn_ms = ms
    session.title = custom_title or session.title
    # `claude -p` and the Agent SDK write an `sdk…` entrypoint, but so does a session a person
    # starts from a phone, whose messages name their author.
    if session.kind == "main" and entrypoint.startswith("sdk") and not typed:
        session.kind = "scripted"
    _mark_main_path(messages)
    return _finalize(session, messages, shapes, events)


def parse_pi(path: Path, relpath: str) -> ParsedFile:
    """Header line plus `message` entries; non-message entries are skipped."""
    lines = _json_lines(path)
    header = json.loads(lines[0]) if lines else {}
    if header.get("type") != "session":
        raise ValueError("pi session file does not start with a session header")
    if header.get("version") == 1:
        raise ValueError("pi session format v1 is unsupported")
    cwd = header.get("cwd")
    session = Session(
        native_id=header.get("id") or path.stem,
        cwd=cwd,
        project_key=cwd.replace("/", "-") if cwd else None,
    )
    parent = header.get("parentSession")
    if parent:
        session.kind = "subagent"
        # parentSession is a path; the parent session id follows the `_` in its file name.
        session.parent_native_id = Path(parent).stem.split("_", 1)[-1]

    model: str | None = None  # set by model_change for later messages that lack one
    messages: list[Message] = []
    shapes: Counter = Counter({"rec:session": 1})
    parent_of: dict[str, str | None] = {}
    for line in lines[1:]:
        rec = json.loads(line)
        rtype = rec.get("type")
        shapes[f"rec:{rtype}"] += 1
        if rec.get("id"):
            parent_of[rec["id"]] = rec.get("parentId")
        if rtype == "model_change":
            model = rec.get("modelId")
            continue
        if rtype == "session_info":
            session.title = rec.get("name")
            continue
        if rtype != "message":
            continue
        msg = rec.get("message") or {}
        role = msg.get("role")
        calls: list[ToolCall] = []
        results: list[tuple[str, bool]] = []
        if role == "toolResult":
            role = "tool_result"
            results.append((msg.get("toolCallId") or "", bool(msg.get("isError"))))
        content = msg.get("content")
        _block_shapes(shapes, content)
        if isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "toolCall":
                    calls.append(
                        ToolCall(
                            call_id=b.get("id") or "",
                            name=b.get("name") or "",
                            arguments=json.dumps(b.get("arguments"), sort_keys=True),
                        )
                    )
        usage = msg.get("usage") or {}
        messages.append(
            Message(
                ord=len(messages),
                native_id=rec.get("id"),
                parent_native_id=rec.get("parentId"),
                on_main_path=False,
                role=role or "user",
                ts=rec.get("timestamp"),
                text=_blocks_text(content),
                model=(msg.get("model") or model) if role == "assistant" else None,
                stop_reason=msg.get("stopReason"),
                input_tokens=usage.get("input"),
                output_tokens=usage.get("output"),
                cache_read_tokens=usage.get("cacheRead"),
                cache_write_tokens=usage.get("cacheWrite"),
                tool_calls=calls,
                results=results,
            )
        )
    _resolve_parents(messages, parent_of)
    _mark_main_path(messages)
    return _finalize(session, messages, shapes, [])


def decode_zstd_lines(path: Path):
    """Concatenated zstd frames -> complete lines, streamed; a truncated tail frame is dropped.

    A generator on purpose: a chunk-heavy dsh log decompresses to many times its size,
    so the whole text must never be held at once.
    """
    import zstandard

    buf = b""
    dctx = zstandard.ZstdDecompressor()
    with path.open("rb") as fh:
        with dctx.stream_reader(fh, read_across_frames=True) as reader:
            try:
                while True:
                    chunk = reader.read(1 << 20)
                    if not chunk:
                        break
                    buf += chunk
                    *complete, buf = buf.split(b"\n")
                    for raw in complete:
                        if raw.strip():
                            yield raw.decode("utf-8", errors="replace")
            except zstandard.ZstdError:
                pass  # truncated final frame: keep whatever decoded before it
    # Whatever is left never saw a newline: an incomplete last line, dropped.


DSH_EVENTS = ("user/message", "assistant/message", "tool/call", "tool/result", "compaction/summary")
# Rows read beside the conversation: a job's times time its tool call, and approvals and
# provider retries are `events` rows.
DSH_SIDE = ("job/settled", "approval/asked", "approval/decided", "llm/retry")
_DSH_KEPT = {"session", "session/title", *DSH_EVENTS, *DSH_SIDE}
# dsh writes `type` first: reading it off the prefix means chunk rows are never JSON-parsed.
# A row that does not start this way is parsed in full instead, so key order is a fast
# path, never a reason to drop a row.
_DSH_TYPE = re.compile(r'\{"type":\s*"([^"]*)"')

# dsh's own bash tool never sets isError on a nonzero exit (verified against the
# live cache: 0 of 53,873 dsh bash results had is_error=1); it only appends this
# marker to the result text, and only on failure (no "[exit code: 0]" was ever
# observed either) — so it is the only signal for a failed bash command.
_DSH_BASH_EXIT_RE = re.compile(r"\[exit code:\s*(-?\d+)\]")


def _dsh_arguments(value) -> str:
    """dsh writes tool/call arguments as a JSON string; unwrap it once so the column
    holds the argument object like the other harnesses do."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            pass  # not JSON after all: keep the string, stored as a JSON string
    return json.dumps(value, sort_keys=True)


def parse_dsh(path: Path, relpath: str) -> ParsedFile:
    """Header frame plus seq-ordered event rows; chunk and control rows are dropped."""
    # Only rows whose type we keep are JSON-parsed; chunk rows dominate the log and
    # are discarded on the cheap prefix match instead.
    shapes: Counter = Counter()
    rows = []
    for line in decode_zstd_lines(path):
        m = _DSH_TYPE.match(line)
        rec = None
        if m:
            rtype = m.group(1)
        else:
            rec = json.loads(line)
            rtype = rec.get("type") if isinstance(rec, dict) else None
        shapes[f"rec:{rtype}"] += 1
        if rtype in _DSH_KEPT:
            rows.append((line, rec if rec is not None else json.loads(line)))
    if not rows or rows[0][1].get("type") != "session":
        raise ValueError("dsh session file does not start with a session header")
    header = rows[0][1]
    session = Session(
        native_id=header.get("id") or path.parent.name,
        cwd=header.get("cwd"),
        project_key=path.parent.parent.name,
        kind="subagent" if header.get("origin") == "subagent" else "main",
        parent_native_id=header.get("parentSession"),
    )
    for _, rec in rows:
        if rec.get("type") == "session/title":
            session.title = (rec.get("data") or {}).get("title")
    jobs, side_events = _dsh_side(rows)

    events = [r for r in rows if r[1].get("type") in DSH_EVENTS]
    events.sort(key=lambda r: r[1].get("seq") or 0)
    messages: list[Message] = []
    last_assistant: Message | None = None
    for line, rec in events:
        data = rec.get("data") or {}
        rtype = rec.get("type")
        ts = to_iso(rec["time"]) if rec.get("time") else None
        if rtype == "compaction/summary":
            messages.append(Message(
                ord=len(messages), native_id=data.get("compactionId"), parent_native_id=None,
                on_main_path=True, role="system", ts=ts, text=_blocks_text(data.get("summary")),
                model=data.get("model"), stop_reason=None, input_tokens=None,
                output_tokens=None,
            ))
            continue
        if rtype == "tool/call":
            # tool/call rows are the source of truth; the assistant block may repeat one.
            if last_assistant is None:
                continue
            call_id = data.get("callId") or ""
            call = next(
                (c for c in last_assistant.tool_calls if c.call_id == call_id), None
            )
            if call is None:
                call = ToolCall(call_id=call_id, name="", arguments="")
                last_assistant.tool_calls.append(call)
            call.name = data.get("name") or ""
            call.arguments = _dsh_arguments(data.get("arguments"))
            continue

        msg = data if rtype == "user/message" else (data.get("message") or {})
        calls: list[ToolCall] = []
        results: list[tuple[str, bool]] = []
        text = _blocks_text(msg.get("content"))
        _block_shapes(shapes, msg.get("content"))
        if rtype == "assistant/message":
            for b in msg.get("content") or []:
                if isinstance(b, dict) and b.get("type") in ("toolCall", "tool-call"):
                    calls.append(
                        ToolCall(
                            call_id=b.get("id") or "",
                            name=b.get("name") or "",
                            arguments=json.dumps(b.get("arguments"), sort_keys=True),
                        )
                    )
        elif rtype == "tool/result":
            # v3 nests tool-result blocks in the message; v4's message is the result
            # itself (toolCallId, isError and text blocks at the message level).
            blocks = [
                b for b in msg.get("content") or []
                if isinstance(b, dict) and b.get("type") in ("tool-result", "toolResult")
            ]
            if not blocks and msg.get("toolCallId"):
                blocks = [msg]
            texts = []
            for b in blocks:
                call_id = b.get("toolCallId") or ""
                block_text = _blocks_text(b.get("content"))
                # data.error is the row-level failure; seen only with isError so far
                is_error = bool(b.get("isError")) or bool(data.get("error"))
                if not is_error and last_assistant is not None:
                    call = next(
                        (c for c in last_assistant.tool_calls if c.call_id == call_id),
                        None,
                    )
                    if call is not None and call.name == "bash":
                        codes = _DSH_BASH_EXIT_RE.findall(block_text)
                        if codes and int(codes[-1]) != 0:
                            is_error = True
                results.append((call_id, is_error))
                texts.append(block_text)
            text = "\n".join(t for t in texts if t)
        source = msg.get("source") or {}
        usage = data.get("usage") or {}
        # source.kind names who wrote a user turn: "user" is the human, every other kind
        # (goal, plugin, agent-instructions, subagent-settled, …) is the harness.
        injected = rtype == "user/message" and source.get("kind") not in (None, "user")
        message = Message(
            ord=len(messages),
            native_id=msg.get("id"),
            parent_native_id=None,  # dsh files carry no intra-file tree
            on_main_path=True,
            role="system" if injected else {"user/message": "user", "assistant/message": "assistant"}.get(
                rtype, "tool_result"
            ),
            ts=ts,
            text=text,
            model=source.get("model"),
            stop_reason="interrupted" if data.get("interrupted") else (
                ((source.get("replayState") or {}).get("response") or {}).get(
                    "stopReason"
                )
            ),
            input_tokens=usage.get("inputTokens"),
            output_tokens=usage.get("outputTokens"),
            cache_read_tokens=usage.get("cacheReadTokens"),
            cache_write_tokens=usage.get("cacheWriteTokens"),
            tool_calls=calls,
            results=results,
        )
        messages.append(message)
        if rtype == "assistant/message":
            last_assistant = message
    for m in messages:
        for c in m.tool_calls:
            if c.call_id in jobs:
                c.started_at, c.ended_at = jobs[c.call_id]
    return _finalize(session, messages, shapes, side_events)


def _dsh_side(rows) -> tuple[dict[str, tuple[str, str]], list[Event]]:
    """Each job's (start, finish) by the tool call it ran, and the approval and retry events."""
    jobs: dict[str, tuple[str, str]] = {}
    events: list[Event] = []
    asked: dict[str, Event] = {}
    for _, rec in rows:
        rtype, data = rec.get("type"), rec.get("data") or {}
        if rtype not in DSH_SIDE:
            continue
        ts = to_iso(rec["time"]) if rec.get("time") else None
        if rtype == "job/settled":
            call_id = (data.get("toolCall") or {}).get("callId")
            if call_id and data.get("startedAt") and data.get("finishedAt"):
                jobs[call_id] = (to_iso(data["startedAt"]), to_iso(data["finishedAt"]))
        elif rtype == "approval/asked":
            ev = asked[data.get("id")] = Event(ts, "approval", data.get("toolName"))
            events.append(ev)
        elif rtype == "approval/decided" and data.get("id") in asked:
            ev = asked[data["id"]]
            ev.value, ev.duration_ms = data.get("outcome"), _ms_between(ev.ts, ts)
        elif rtype == "llm/retry":
            failure = data.get("failure") or {}
            events.append(Event(ts, "api_error", failure.get("code"), failure.get("message")))
    return jobs, events


PARSERS = {"claude": parse_claude, "pi": parse_pi, "dsh": parse_dsh}

# Every record and content-block shape each harness writes, and what the parser does with
# it. A shape missing here is new (usually a harness upgrade): ingest prints a `coverage:`
# line for it and `transcripts.py coverage` exits 1, so new data is triaged, not lost.
_PARSED = "parsed"
_BOOKKEEPING = "skip: harness bookkeeping, no conversation"
_CONTEXT = "skip: harness-injected context or state, re-sent every turn"
_REASONING = "skip: reasoning is not indexed (decided 2026-11-01)"
_IMAGE = "skip: image, no text"
_STREAM = "skip: streaming delta of a message that is stored whole"
COVERAGE: dict[str, dict[str, str]] = {
    "claude": {
        **dict.fromkeys((
            "rec:user", "rec:assistant", "rec:ai-title", "rec:custom-title",
            "rec:attachment/queued_command", "block:text", "block:tool_use", "block:tool_result",
            "block:tool_result>str", "block:tool_result>text",
        ), _PARSED),
        **dict.fromkeys(("rec:attachment/hook_success", "rec:attachment/hook_additional_context"),
                        "parsed: additionalContext of SessionStart, UserPromptSubmit and PreToolUse"),
        "rec:system/stop_hook_summary": "parsed: hookAdditionalContext, and each hook's durationMs",
        **dict.fromkeys(("rec:api-request", "rec:permission-mode", "rec:pr-link",
                         "rec:system/model_fallback", "rec:system/api_error"),
                        "parsed: an events row"),
        "block:tool_result>document": "skip: document attachment, no text",
        "rec:system/turn_duration": "parsed: the turn's durationMs, on its last message",
        "rec:call-started": "parsed: a tool call's start time",
        "rec:attachment/output_style_instructions": "parsed: the style's text, once per change",
        "rec:attachment/pdf_reference": "skip: uploaded-file reference; the user message carries the text",
        "block:thinking": _REASONING,
        "block:redacted_thinking": _REASONING,
        "block:image": _IMAGE,
        "block:tool_result>image": _IMAGE,
        "block:tool_result>tool_reference": "skip: deferred-tool reference, no text",
        **dict.fromkeys(("block:server_tool_use", "block:advisor_tool_result", "block:fallback"),
                        "skip: server-side tool, result is in the assistant text"),
        "rec:queue-operation": "skip: queue bookkeeping; the prompt is a user record or queued_command",
        "rec:system/compact_boundary": "skip: marker; the summary is the isCompactSummary record",
        **dict.fromkeys((f"rec:{t}" for t in (
            "agent-name", "agent-setting", "api-request-blob", "api-request-route", "api-request-shape",
            "artifact-autoreact-ledger", "artifact-comment-monitor", "atis-latch", "bridge-session",
            "continued-in", "cost-state", "data-flow-incomplete", "data-flow-records", "derived-from",
            "failed", "file-history-delta", "file-history-snapshot",
            "fork-context-ref", "frame-link", "history-suppression", "last-prompt", "launched",
            "mode", "relocated", "result", "session-owner", "started", "tools-used",
            "worktree-state", "system", "system/agents_killed", "system/away_summary",
            "system/bridge_status", "system/informational", "system/local_command",
            "system/model_refusal_fallback", "system/permission_retry", "system/scheduled_task_fire",
        )), _BOOKKEEPING),
        **dict.fromkeys((f"rec:attachment/{t}" for t in (
            "agent_listing_delta", "auto_mode", "auto_mode_exit", "auto_mode_rules", "bash_output_audience_note",
            "batching_reminder_sent", "command_permissions", "compact_file_reference",
            "credential_org", "critical_system_reminder", "date", "date_change", "deferred_tools_delta",
            "deferred_tools_record", "diagnostics", "dynamic_skill", "edited_text_file",
            "environment", "file", "goal_status", "hook_blocking_error", "hook_cancelled",
            "hook_non_blocking_error", "hook_system_message", "inlined_image_paths",
            "instructions", "invoked_skills", "max_turns_reached", "mcp_instructions_delta",
            "model", "nested_memory", "opened_file_in_ide", "output_style",
            "plan_file_reference", "plan_mode", "plan_mode_exit",
            "plan_mode_reentry", "prompt_snapshot", "read_truncation_notice",
            "remote_session_change", "routine_fire", "selected_lines_in_ide", "session_context",
            "session_cron_carry", "silent_turn_reminder", "skill_listing", "skill_mention",
            "structured_output", "task_reminder", "task_status", "thinking_drop",
            "thinking_stripped", "total_tokens_reminder", "ultra_effort_enter",
            "ultra_effort_exit", "ultrathink_effort", "unknown_command_fallback",
            "workflow_keyword_request",
        )), _CONTEXT),
    },
    "pi": {
        **dict.fromkeys(("rec:session", "rec:message", "rec:model_change", "rec:session_info",
                         "block:text", "block:toolCall"), _PARSED),
        "block:thinking": _REASONING,
        "block:image": _IMAGE,
        "rec:compaction": "skip: summary of entries that stay in the file",
        **dict.fromkeys(("rec:thinking_level_change", "rec:custom", "rec:custom_message"),
                        _BOOKKEEPING),
    },
    "dsh": {
        **dict.fromkeys(tuple(f"rec:{t}" for t in _DSH_KEPT), _PARSED),
        "rec:job/settled": "parsed: the job's start and finish time its tool call",
        **dict.fromkeys(("rec:approval/asked", "rec:approval/decided", "rec:llm/retry"),
                        "parsed: an events row"),
        "rec:job/registered": "skip: job/settled repeats it with the finish time",
        **dict.fromkeys(("rec:team/member", "rec:team/task"), _BOOKKEEPING),
        **dict.fromkeys(("block:text", "block:tool-result", "block:tool-result>text",
                         "block:toolResult"), _PARSED),
        **dict.fromkeys(("block:tool-call", "block:toolCall"),
                        "parsed: from its tool/call row, which carries the same call"),
        "block:reasoning": _REASONING,
        **dict.fromkeys(("block:image", "block:tool-result>image"), _IMAGE),
        "block:file": "skip: attachment reference, no text",
        **dict.fromkeys((f"rec:{t}" for t in (
            "assistant/chunk", "reasoning-chunks", "text-chunks", "tool-call-chunks",
        )), _STREAM),
        "rec:agent/inbox/spliced": "skip: copies of user/message rows (671 of 674 checked)",
        **dict.fromkeys(("rec:system/message", "rec:developer/message", "rec:request/header",
                         "rec:request/context"), "skip: system prompt or provider request"),
        **dict.fromkeys((f"rec:{t}" for t in (
            "agent-preset/selected", "approval/policy",
            "assistant/attempt", "command/done", "command/run", "compaction/end",
            "compaction/prune", "compaction/start", "deliverables/presented", "goal/change",
            "llm/retry-started",
            "model/selection", "permission/preset", "plan/mode", "sandbox/mode",
            "session/end-seed", "session/title-llm-request", "step/end", "step/start",
            "subagent/catalog", "subagent/descriptor", "subagent/model-selection-policy",
            "todo/write", "tool-workflow/agent-end", "tool-workflow/agent-start",
            "tool-workflow/run-end", "tool-workflow/run-start", "tool/code-dispatch",
            "tool/code-dispatch-start", "turn/end", "turn/start", "working-directory/change",
            "workspace/changes",
        )), _BOOKKEEPING),
    },
}


# --------------------------------------------------------------- ingest: write


def _record_file(conn, harness: str, relpath: str, st, status: str, error) -> int:
    """Replace the file's row; the cascade drops the sessions parsed from it before."""
    _fts_forget(conn, [relpath])
    conn.execute("DELETE FROM files WHERE relpath = ?", (relpath,))
    cur = conn.execute(
        "INSERT INTO files (harness, relpath, size, mtime, parser_version, status,"
        " error, parsed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            harness,
            relpath,
            st.st_size,
            int(st.st_mtime),
            PARSER_VERSION,
            status,
            error,
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    return cur.lastrowid


def _duplicate_session_id(conn, harness: str, native_id: str, parsed: ParsedFile) -> int | None:
    """The id of an existing (harness, native_id) session whose CONTENT matches
    `parsed`, if any — the same fingerprint (message count and first/last original
    record).

    A bare native_id match is not enough to call two sessions duplicates: a
    subagent tool can give its own log a generic filename (e.g. a workflow's
    `journal.jsonl`), and that filename becomes its native_id too, so unrelated
    workflow runs collide on it. Treating that collision as a duplicate would
    silently drop real, distinct content — the opposite of what this function
    exists to prevent. A byte-identical alias copy (two host project
    directories aliasing the same repo checkout) matches on all of these; a
    coincidental id collision between different real content will not.
    """
    row = conn.execute(
        "SELECT id FROM sessions WHERE harness = ? AND native_id = ? AND fingerprint = ?"
        " LIMIT 1",
        (harness, native_id, parsed.session.fingerprint),
    ).fetchone()
    return row[0] if row else None


def _is_prefix_copy(conn, old_id: int, n_old: int, parsed: ParsedFile) -> bool:
    """Whether the stored session and `parsed` share their first message and the last
    message the shorter one holds, i.e. one is the other cut short. Claude leaves that
    when a session is resumed from another project directory (a renamed checkout): the
    old directory keeps the log up to the resume, the new one gets all of it."""
    k = min(n_old, len(parsed.messages))
    if k == 0:
        return False
    stored = {ord_: tuple(rest) for ord_, *rest in conn.execute(
        "SELECT ord, native_id, role, text FROM messages WHERE session_id = ? AND ord IN (0, ?)",
        (old_id, k - 1),
    )}
    new = parsed.messages
    return all(new[o].native_id is not None
               and stored.get(o) == (new[o].native_id, new[o].role, new[o].text)
               for o in (0, k - 1))


def _insert_parsed(conn, file_id: int, harness: str, parsed: ParsedFile) -> bool:
    """Insert the parsed session, its messages and tool calls. Returns False (and
    inserts nothing) when a session with matching CONTENT for (harness, native_id)
    already exists under a different file — see `_duplicate_session_id` — or when this
    file is a shorter prefix copy of a stored one (`_is_prefix_copy`); a shorter stored
    copy is replaced instead.

    Two host project directories can alias the same repo checkout — e.g. a plain
    symlink and a dotted one both pointing at the same clone — each holding a
    byte-identical copy of the same session file, and export has no way to tell
    they are the same repo. `_record_file` has already dropped this file's own
    prior session via cascade, so a matching row still present here belongs to
    another file. Keeping exactly one row per (harness, native_id) for TRUE
    duplicates is what lets an already-duplicated database heal on the next
    `ingest` (no `--rebuild` needed): bumping PARSER_VERSION forces every
    duplicate file to be re-parsed, and whichever one is processed last in this
    run keeps its session — the two copies are identical content, so which
    survives does not matter, only that exactly one does.
    """
    s = parsed.session
    if _duplicate_session_id(conn, harness, s.native_id, parsed) is not None:
        return False
    # A resumed session's stale prefix copy: only the longest copy is kept, whichever
    # file is parsed first, or every reader of that id meets two sessions.
    for old_id, n_old, old_relpath in conn.execute(
        "SELECT s.id, count(m.id), f.relpath FROM sessions s JOIN files f ON f.id = s.file_id"
        " LEFT JOIN messages m ON m.session_id = s.id"
        " WHERE s.harness = ? AND s.native_id = ? GROUP BY s.id",
        (harness, s.native_id),
    ).fetchall():
        if not _is_prefix_copy(conn, old_id, n_old, parsed):
            continue
        if n_old >= len(parsed.messages):
            return False
        _fts_forget(conn, [old_relpath])
        conn.execute("DELETE FROM sessions WHERE id = ?", (old_id,))
    cur = conn.execute(
        "INSERT INTO sessions (harness, native_id, file_id, cwd, project_key, kind,"
        " parent_native_id, started_at, ended_at, model, title, fingerprint, parent_call_id)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            harness,
            s.native_id,
            file_id,
            s.cwd,
            s.project_key,
            s.kind,
            s.parent_native_id,
            s.started_at,
            s.ended_at,
            s.model,
            s.title,
            s.fingerprint,
            s.parent_call_id,
        ),
    )
    session_id = cur.lastrowid
    # SQLite would reuse the ids of a re-parsed file's deleted rows, which sit at the
    # top; ids at or below fts_max_id must never be reused, or the next FTS batch
    # (`id > fts_max_id`) misses the new rows.
    first_id = max(
        conn.execute("SELECT coalesce(max(id), 0) FROM messages").fetchone()[0],
        _fts_max_id(conn) or 0,
    ) + 1
    # Ids are assigned here, so each result's message id is known before any insert
    # and a tool call goes in already linked. As the per-result UPDATE did, a call
    # takes the last result naming its call id, anywhere in the session.
    results: dict[str, tuple[int, int]] = {}
    for i, m in enumerate(parsed.messages):
        for call_id, is_error in m.results:
            results[call_id] = (first_id + i, int(is_error))
    conn.executemany(
        "INSERT INTO messages (id, session_id, ord, native_id, parent_native_id,"
        " on_main_path, role, ts, text, model, stop_reason, input_tokens,"
        " output_tokens, injected, norm_key, harness, cache_read_tokens,"
        " cache_write_tokens, turn_ms)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                first_id + i,
                session_id,
                m.ord,
                m.native_id,
                m.parent_native_id,
                int(m.on_main_path),
                m.role,
                m.ts,
                m.text,
                m.model,
                m.stop_reason,
                m.input_tokens,
                m.output_tokens,
                int(m.injected),
                _norm_key(m.text),
                harness,
                m.cache_read_tokens,
                m.cache_write_tokens,
                m.turn_ms,
            )
            for i, m in enumerate(parsed.messages)
        ],
    )
    conn.executemany(
        "INSERT INTO tool_calls (message_id, call_id, name, arguments, harness,"
        " result_message_id, is_error, duration_ms, background)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (first_id + i, c.call_id, c.name, c.arguments, harness,
             *results.get(c.call_id, (None, None)), c.duration_ms, int(c.background))
            for i, m in enumerate(parsed.messages)
            for c in m.tool_calls
        ],
    )
    conn.executemany(
        "INSERT INTO events (session_id, ts, kind, name, value, duration_ms)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        [(session_id, e.ts, e.kind, e.name, e.value, e.duration_ms) for e in parsed.events],
    )
    return True


class LockBusy(Exception):
    """Another process holds `<dest>/ingest.lock`."""

    def __init__(self, pid: str):
        super().__init__(f"another ingest is running (pid {pid})")


@contextlib.contextmanager
def ingest_lock(dest_root: Path):
    """Exclusive, non-blocking flock on `<dest>/ingest.lock`. The kernel drops it when
    the holder exits or crashes, so there is never a stale lock to clean up."""
    fd = os.open(dest_root / "ingest.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            holder = os.pread(fd, 32, 0).decode(errors="replace").strip()
            raise LockBusy(holder or "?") from None
        # Truncate only once held, so a refused run never erases the holder's pid.
        os.ftruncate(fd, 0)
        os.pwrite(fd, f"{os.getpid()}\n".encode(), 0)
        yield
    finally:
        os.close(fd)


@dataclass
class IngestResult:
    parsed: int
    unchanged: int
    errors: int
    duplicates: int
    removed: int


def needs_full_build(dest_root: Path) -> bool:
    """True when there is no index, its schema is older than this code, or it was
    built by an older PARSER_VERSION (every file would be re-parsed anyway). A newer
    schema or parser raises: copies of the module at different versions must never
    rebuild over each other."""
    db_path = dest_root / "transcripts.db"
    if not db_path.exists():
        return True
    conn = sqlite3.connect(db_path, timeout=5.0)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version > len(MIGRATIONS):
            raise RuntimeError(
                f"transcripts.db is at schema {version}, newer than this code"
            )
        if version < len(MIGRATIONS):
            return True
        row = conn.execute(
            "SELECT value FROM meta WHERE key = 'parser_version'"
        ).fetchone()
    finally:
        conn.close()
    built = int(row[0]) if row else 0
    if built > PARSER_VERSION:
        raise RuntimeError(f"transcripts.db was built by parser {built}, newer than this code")
    return built < PARSER_VERSION


def full_build(dest_root: Path) -> IngestResult:
    """Build a new generation under `gens/`, then swap the `transcripts.db` symlink onto
    it in one rename. Readers that opened the old generation keep reading it; readers
    opened after the swap see the new one. The live file is never written."""
    gens = dest_root / "gens"
    gens.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    name = f"transcripts-{stamp}.db"
    n = 0
    while (gens / name).exists():  # a second build within the same second
        n += 1
        name = f"transcripts-{stamp}-{n}.db"
    conn = _connect(gens / name)
    # The big tables load without their secondary indexes, which are built once at the
    # end; the sessions indexes stay, the duplicate check looks sessions up by them. So do those
    # of the foreign keys: without them, dropping a superseded copy scans a table per message.
    secondary = conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND sql IS NOT NULL"
        " AND tbl_name IN ('messages', 'tool_calls') AND name NOT IN"
        " ('messages_session_id', 'tool_calls_message_id', 'tool_calls_result_message_id')"
    ).fetchall()
    for index_name, _ in secondary:
        conn.execute(f"DROP INDEX {index_name}")
    result = _ingest_files(conn, dest_root, files_per_commit=200)
    t0 = time.monotonic()
    for _, sql in secondary:
        conn.execute(sql)
    conn.commit()
    print(f"timing: indexes={time.monotonic() - t0:.1f}s", file=sys.stderr)
    conn.close()
    # Finish the generation before it goes live, so no reader sees it un-annotated.
    _post_ingest(dest_root, gens / name, result)
    conn = _connect(gens / name)
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
            [
                ("schema_version", str(len(MIGRATIONS))),
                ("parser_version", str(PARSER_VERSION)),
                ("built_at", datetime.now(timezone.utc).isoformat()),
            ],
        )
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    conn.close()

    live = dest_root / "transcripts.db"
    was_plain_file = live.exists() and not live.is_symlink()
    link = dest_root / "transcripts.db.tmp-link"
    link.unlink(missing_ok=True)  # left by a run that crashed between these two lines
    link.symlink_to(Path("gens") / name)
    os.replace(link, live)
    keep = {name, f"{name}-wal", f"{name}-shm"}
    for f in gens.iterdir():
        if f.name not in keep:
            f.unlink()  # a reader still holding an old generation keeps it until it closes
    if was_plain_file:
        for suffix in ("-wal", "-shm"):
            (dest_root / f"transcripts.db{suffix}").unlink(missing_ok=True)
    # After the swap, so review never waits for it; searches refuse until it is done.
    print("parsed; building the full-text index, which prints nothing until it is done",
          file=sys.stderr, flush=True)
    build_fts(dest_root)
    return result


def ingest(dest_root: Path, rebuild: bool) -> IngestResult:
    """Under the lock: a full build into a new generation when `rebuild` or
    `needs_full_build`, else an incremental pass over the live one; then annotate.
    Raises LockBusy when another run holds the lock."""
    with ingest_lock(dest_root):
        if rebuild or needs_full_build(dest_root):
            print("full build: parsing every file in the cache, not only the changed ones, then"
                  " building the full-text index; several minutes on a large cache",
                  file=sys.stderr, flush=True)
            return full_build(dest_root)
        conn = open_db(dest_root)
        result = _ingest_files(conn, dest_root, files_per_commit=1)
        _fts_add_new(conn)
        conn.close()
        _post_ingest(dest_root, dest_root / "transcripts.db", result)
    return result


def build_fts(dest_root: Path) -> None:
    """Rebuild `messages_fts` over every message of the live index in one pass and
    record the highest message id it covers. The caller holds the ingest lock."""
    t0 = time.monotonic()
    conn = open_db(dest_root)
    # `PRAGMA optimize` counted the empty full-text table as two rows, and with that number FTS5
    # scans its whole index for each segment it merges away. Not a DELETE: this connection would
    # go on planning with the old number.
    conn.execute("UPDATE sqlite_stat1 SET stat = '1000000' WHERE tbl = 'messages_fts_data'")
    conn.execute("ANALYZE sqlite_schema")
    with conn:
        conn.execute("INSERT INTO messages_fts(messages_fts) VALUES('rebuild')")
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value)"
            " SELECT 'fts_max_id', coalesce(max(id), 0) FROM messages"
        )
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('fts_dirty', '0')")
    conn.close()
    print(f"timing: fts={time.monotonic() - t0:.1f}s", file=sys.stderr)


def _fts_max_id(conn) -> int | None:
    """The highest message id `messages_fts` covers, or None when the index has not
    been built or is marked dirty (then only `fts` can make it current)."""
    meta = dict(
        conn.execute("SELECT key, value FROM meta WHERE key IN ('fts_max_id', 'fts_dirty')")
    )
    if meta.get("fts_dirty") != "0" or "fts_max_id" not in meta:
        return None
    return int(meta["fts_max_id"])


def _mark_fts_dirty(conn, err: Exception) -> None:
    """A failed FTS update leaves the run successful; searches refuse until `fts` runs."""
    print(f"warning: full-text index update failed ({err!r}); run `fts`", file=sys.stderr)
    conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('fts_dirty', '1')")


def _fts_forget(conn, relpaths: list[str]) -> None:
    """Remove these files' indexed text before their rows are deleted: an
    external-content index needs the old text to remove it. Runs in the caller's
    transaction."""
    max_id = _fts_max_id(conn)
    if max_id is None or not relpaths:
        return
    try:
        conn.executemany(
            "INSERT INTO messages_fts(messages_fts, rowid, text)"
            " SELECT 'delete', m.id, m.text FROM messages m"
            " JOIN sessions s ON s.id = m.session_id JOIN files f ON f.id = s.file_id"
            " WHERE f.relpath = ? AND m.id <= ?",
            [(r, max_id) for r in relpaths],
        )
    except sqlite3.Error as e:
        _mark_fts_dirty(conn, e)


def _fts_add_new(conn) -> None:
    """Index the messages this run inserted (every id above fts_max_id) in one batch."""
    max_id = _fts_max_id(conn)
    if max_id is None:
        return
    t0 = time.monotonic()
    try:
        with conn:
            conn.execute(
                "INSERT INTO messages_fts(rowid, text) SELECT id, text FROM messages"
                " WHERE id > ?",
                (max_id,),
            )
            conn.execute(
                "INSERT OR REPLACE INTO meta (key, value)"
                " SELECT 'fts_max_id', max(?, coalesce(max(id), 0)) FROM messages",
                (max_id,),
            )
    except sqlite3.Error as e:
        with conn:
            _mark_fts_dirty(conn, e)
    print(f"timing: fts_batch={time.monotonic() - t0:.1f}s", file=sys.stderr)


def _update_signals(conn) -> int:
    """Store `session_signals` for every main session without a current row; returns how
    many were computed.

    One path for a full build, an incremental run and a SIGNALS_VERSION change: a re-parsed
    or removed file's sessions lose their rows through the cascade, a stale version's rows
    are deleted here, and whatever main session is left without a row is computed from its
    stored messages.
    """
    with conn:
        conn.execute(
            "DELETE FROM session_signals WHERE signals_version != ?", (signals.SIGNALS_VERSION,)
        )
        conn.execute(
            "CREATE TEMP TABLE signal_targets (id INTEGER PRIMARY KEY, harness TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO signal_targets SELECT s.id, s.harness FROM sessions s"
            " LEFT JOIN session_signals g ON g.session_id = s.id"
            " WHERE s.kind = 'main' AND g.session_id IS NULL"
        )
        harness = dict(conn.execute("SELECT id, harness FROM signal_targets"))
        counts = dict(conn.execute(
            "SELECT m.session_id, count(*) FROM messages m"
            " JOIN signal_targets t ON t.id = m.session_id GROUP BY m.session_id"
        ))
        # "Ends on the user" means the user said something last, not that the harness
        # appended a system-reminder to the session; strip first and require a remainder.
        ends_on_user: set[int] = set()
        for session_id, role, text in conn.execute(
            "SELECT m.session_id, m.role, m.text FROM messages m"
            " JOIN (SELECT m.session_id, max(m.ord) AS mo FROM messages m"
            "       JOIN signal_targets t ON t.id = m.session_id GROUP BY m.session_id) x"
            "   ON x.session_id = m.session_id AND x.mo = m.ord"
        ):
            if role == "user" and signals.human_text(text or "", harness[session_id]):
                ends_on_user.add(session_id)
        # Short user turns only: a correction is a sentence, not a briefing. The length
        # bound keeps whole transcripts out of memory; boilerplate is stripped first
        # because a two-word correction can arrive glued to a 4 KB system-reminder.
        corrections: dict[int, str] = {}
        for session_id, text in conn.execute(
            "SELECT m.session_id, m.text FROM messages m"
            " JOIN signal_targets t ON t.id = m.session_id"
            " WHERE m.role = 'user' AND length(m.text) <= ? ORDER BY m.id",
            (signals.SIGNAL_TEXT_MAX,),
        ):
            if session_id in corrections:
                continue
            clean = signals.correction_text(text or "", harness[session_id])
            if clean:
                corrections[session_id] = clean
        conn.executemany(
            "INSERT INTO session_signals (session_id, signals_version, message_count,"
            " ends_on_user, correction) VALUES (?, ?, ?, ?, ?)",
            [
                (sid, signals.SIGNALS_VERSION, counts.get(sid, 0),
                 int(sid in ends_on_user), corrections.get(sid))
                for sid in harness
            ],
        )
        conn.execute("DROP TABLE signal_targets")
    return len(harness)


def _post_ingest(dest_root: Path, db_path: Path, result: IngestResult) -> None:
    """Session signals after every run (a SIGNALS_VERSION change parses no file); FTS
    merge and `injected` annotation for the database at `db_path` after a run that
    parsed files."""
    t0 = time.monotonic()
    conn = _connect(db_path)
    computed = _update_signals(conn)
    conn.close()
    print(f"timing: signals={time.monotonic() - t0:.1f}s sessions={computed}", file=sys.stderr)
    if not result.parsed:
        return
    # Each incremental FTS batch adds a segment; a merge keeps searches fast.
    t0 = time.monotonic()
    conn = _connect(db_path)
    conn.execute("INSERT INTO messages_fts(messages_fts) VALUES('optimize')")
    conn.commit()
    conn.close()
    t1 = time.monotonic()
    annotate(dest_root, db_path=db_path)
    print(
        f"timing: fts_optimize={t1 - t0:.1f}s annotate={time.monotonic() - t1:.1f}s",
        file=sys.stderr,
    )


def _ingest_files(
    conn: sqlite3.Connection, dest_root: Path, *, files_per_commit: int
) -> IngestResult:
    """Parse every new or changed raw file into `conn`'s database, committing after
    every `files_per_commit` files (an uncommitted batch is lost if the run fails)."""
    known = {
        row[0]: (row[1], row[2], row[3])
        for row in conn.execute(
            "SELECT relpath, size, mtime, parser_version FROM files"
        )
    }
    parsed_count = unchanged = errors = duplicates = 0
    unknown: dict[tuple[str, str], list] = {}  # (harness, shape) -> [count, first relpath]
    raw_files = iter_raw_files(dest_root)
    # A row whose file left the indexed set (deleted, or a dsh log superseded by
    # a newer session.vN sibling) is stale; the cascade drops its sessions, so an
    # incremental run ends where --rebuild would.
    current = {path.relative_to(dest_root).as_posix() for _, path in raw_files}
    stale = [relpath for relpath in known if relpath not in current]
    with conn:
        _fts_forget(conn, stale)
        conn.executemany("DELETE FROM files WHERE relpath = ?", [(r,) for r in stale])
    start = last_progress = time.monotonic()
    parse_s = insert_s = 0.0
    pending = 0  # files written since the last commit
    for done, (harness, path) in enumerate(raw_files, 1):
        if pending >= files_per_commit:
            conn.commit()
            pending = 0
        now = time.monotonic()
        if now - last_progress >= PROGRESS_EVERY_S:
            last_progress = now
            elapsed = now - start
            print(
                f"progress: {done - 1}/{len(raw_files)} files"
                f" ({(done - 1) / elapsed:.1f}/s) elapsed={elapsed:.0f}s"
                f" parse={parse_s:.0f}s insert={insert_s:.0f}s",
                file=sys.stderr,
            )
        relpath = path.relative_to(dest_root).as_posix()
        st = path.stat()
        if known.get(relpath) == (st.st_size, int(st.st_mtime), PARSER_VERSION):
            unchanged += 1
            continue
        t0 = time.monotonic()
        try:
            parsed = PARSERS[harness](path, relpath)
        except Exception as e:  # one bad file is recorded, never stops the run
            _record_file(conn, harness, relpath, st, "error", repr(e))
            pending += 1
            errors += 1
            print(f"error: {relpath}: {e!r}", file=sys.stderr)
            continue
        t1 = time.monotonic()
        for shape, n in parsed.shapes.items():
            if shape not in COVERAGE[harness]:
                unknown.setdefault((harness, shape), [0, relpath])[0] += n
        file_id = _record_file(conn, harness, relpath, st, "ok", None)
        pending += 1
        if not _insert_parsed(conn, file_id, harness, parsed):
            duplicates += 1
        t2 = time.monotonic()
        parse_s += t1 - t0
        insert_s += t2 - t1
        if t2 - t0 >= SLOW_FILE_S:
            print(
                f"slow: {relpath} parse={t1 - t0:.1f}s insert={t2 - t1:.1f}s"
                f" bytes={st.st_size} messages={len(parsed.messages)}"
                f" tool_calls={sum(len(m.tool_calls) for m in parsed.messages)}",
                file=sys.stderr,
            )
        parsed_count += 1
    conn.commit()
    for (harness, shape), (n, relpath) in sorted(unknown.items()):
        print(f"coverage: {harness} {shape} unknown x{n} (e.g. {relpath})", file=sys.stderr)
    print(
        f"ingest: parsed={parsed_count} unchanged={unchanged} errors={errors}"
        f" duplicates={duplicates} removed={len(stale)}"
    )
    print(
        f"timing: files={time.monotonic() - start:.1f}s parse={parse_s:.1f}s"
        f" insert={insert_s:.1f}s",
        file=sys.stderr,
    )
    return IngestResult(parsed_count, unchanged, errors, duplicates, len(stale))


def _norm_text(text: str) -> str:
    """Whitespace-collapsed, lowercased key for near-duplicate detection."""
    return " ".join(text.split()).lower()


def _norm_key(text: str) -> str:
    """A fixed-size digest of the normalized text; identical text ⇒ identical key.

    The normalized text of a large tool result can run to hundreds of KB, and
    storing it in the (norm_key, session_id) index made a rebuild crawl. A
    SHA-256 digest keeps the index at 64 bytes per row with the same grouping
    semantics (collisions are astronomically unlikely).
    """
    key = _norm_text(text)
    return hashlib.sha256(key.encode()).hexdigest() if key else ""


# A repeated user row shorter than this is a human reply or command ("yes", "go", "commit and
# push", "/compact"), not a standing instruction: harness injections are system rows since
# parser v11, and repeated instruction text is long. 770 short human rows were flagged
# before this bound (seen 2026-11-16).
INJECTED_USER_MIN_CHARS = 200


def annotate(
    dest_root: Path,
    min_sessions: int = 3,
    exclude_roles: tuple[str, ...] = ("tool_result",),
    *,
    db_path: Path | None = None,
) -> int:
    """Flag standing-instruction boilerplate as `injected` so a query can exclude it.

    A message is `injected` when it is a `system` message (the canonical injected
    context), or when its normalized text appears, outside the excluded roles, in
    `min_sessions` or more distinct sessions — the signature of a standing
    instruction the harness prepends to every session (e.g. the AGENTS.md
    "always check for a dev container first" rule). A user row shorter than
    `INJECTED_USER_MIN_CHARS` is never flagged that way: it is something the human
    typed, however often they type it. `tool_result` messages are
    excluded by default so a recurring *error* (identical text across sessions) is
    not mistaken for boilerplate and hidden from issue hunts.

    Idempotent: it recomputes from the index and writes only rows whose flag changed,
    so it can be re-run after any ingest. Returns the number of messages flagged. `db_path`
    defaults to the live index; a full build passes its new generation.
    """
    conn = _connect(db_path or dest_root / "transcripts.db")
    total = conn.execute("SELECT count(*) FROM messages").fetchone()[0]
    if total:
        populated = conn.execute(
            "SELECT count(*) FROM messages WHERE norm_key != ''"
        ).fetchone()[0]
        if populated == 0:
            conn.close()
            raise RuntimeError("run 'ingest --rebuild' to populate norm_key")
    role_clause = ""
    params: tuple = (min_sessions,)
    if exclude_roles:
        role_placeholders = ",".join("?" * len(exclude_roles))
        role_clause = f" AND role NOT IN ({role_placeholders})"
        # Placeholder order: inner group roles, HAVING min_sessions, outer roles.
        params = (*exclude_roles, min_sessions, *exclude_roles)
    # The norm_key / role / injected covering indexes keep every statement off
    # the big text column. Only rows whose flag changes are written.
    conn.execute("CREATE TEMP TABLE annotate_target (id INTEGER PRIMARY KEY)")
    conn.execute(
        f"INSERT INTO annotate_target SELECT id FROM messages WHERE norm_key IN ("
        f" SELECT norm_key FROM messages WHERE norm_key != ''{role_clause}"
        f" GROUP BY norm_key HAVING COUNT(DISTINCT session_id) >= ?)"
        f"{role_clause} AND NOT (role = 'user' AND length(text) < ?)",
        (*params, INJECTED_USER_MIN_CHARS),
    )
    flagged = conn.execute("SELECT count(*) FROM annotate_target").fetchone()[0]
    conn.execute(
        "INSERT OR IGNORE INTO annotate_target SELECT id FROM messages WHERE role = 'system'"
    )
    conn.execute(
        "UPDATE messages SET injected = 0 WHERE injected = 1"
        " AND id NOT IN (SELECT id FROM annotate_target)"
    )
    conn.execute(
        "UPDATE messages SET injected = 1 WHERE injected = 0"
        " AND id IN (SELECT id FROM annotate_target)"
    )
    conn.commit()
    conn.close()
    print(
        f"annotate: injected={flagged}"
        f" (min_sessions={min_sessions}, exclude_roles={','.join(exclude_roles)})"
    )
    return flagged


def stats(conn) -> str:
    """One table: files by status, sessions, messages and tool calls per harness."""
    header = ("harness", "files", "ok", "error", "sessions", "messages", "tool_calls")
    rows: list[tuple] = []
    for harness in HARNESSES:
        counts = dict(
            conn.execute(
                "SELECT status, count(*) FROM files WHERE harness = ? GROUP BY status",
                (harness,),
            )
        )
        rows.append(
            (
                harness,
                sum(counts.values()),
                counts.get("ok", 0),
                counts.get("error", 0),
                conn.execute(
                    "SELECT count(*) FROM sessions WHERE harness = ?", (harness,)
                ).fetchone()[0],
                # The denormalized harness columns make these covering-index
                # counts instead of per-row joins against the big tables.
                conn.execute(
                    "SELECT count(*) FROM messages WHERE harness = ?", (harness,)
                ).fetchone()[0],
                conn.execute(
                    "SELECT count(*) FROM tool_calls WHERE harness = ?", (harness,)
                ).fetchone()[0],
            )
        )
    rows.append(("total", *(sum(r[i] for r in rows) for i in range(1, len(header)))))
    widths = [max(len(str(r[i])) for r in (header, *rows)) for i in range(len(header))]
    out = []
    for row in (header, *rows):
        cells = [str(row[0]).ljust(widths[0])]
        cells += [str(c).rjust(widths[i + 1]) for i, c in enumerate(row[1:])]
        out.append("  ".join(cells).rstrip())
    return "\n".join(out)


# ------------------------------------------------------------------- commands


def _export(harnesses, args) -> dict:
    dest_root = resolve_dest(args.dest)
    with _timed("export"):
        sources = discover(harnesses)
        for harness in harnesses:
            if not any(s["harness"] == harness for s in sources):
                print(f"no {harness} transcript sources found", file=sys.stderr)
        manifest = export_sources(dest_root, sources, args.dry_run)
        if not args.dry_run:
            with _replacing(dest_root / "manifest.json") as tmp:
                tmp.write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def cmd_export(args) -> int:
    """1 when a file or a volume could not be exported; the rest was."""
    manifest = _export([args.harness], args)
    if args.json:
        print(json.dumps(manifest, indent=2))
    return int(manifest["failed"] > 0)


def cmd_ingest(args) -> int:
    """0 when the run completed, even with parse errors (recorded in `files`); 75
    when another run holds the lock; any other failure raises (exit 1)."""
    try:
        result = ingest(resolve_dest(args.dest), args.rebuild)
    except LockBusy as e:
        print(e, file=sys.stderr)
        return 75
    if result.errors:
        print(
            f"errors: {result.errors} files failed to parse (see files.status='error')",
            file=sys.stderr,
        )
    return 0


def cmd_refresh(args) -> int:
    """Export every harness, then ingest; a dry run only plans the exports. Exits as ingest does:
    what could not be exported is printed, and the next run tries it again."""
    _export(HARNESSES, args)
    return 0 if args.dry_run else cmd_ingest(args)


def cmd_stats(args) -> int:
    conn = open_db(resolve_dest(args.dest))
    print(stats(conn))
    conn.close()
    return 0


def cmd_annotate(args) -> int:
    roles = tuple(args.exclude_role) if args.exclude_role else ("tool_result",)
    dest_root = resolve_dest(args.dest)
    try:
        with ingest_lock(dest_root):
            annotate(dest_root, args.min_sessions, roles)
            return 0  # never the flagged count: 75 means "lock busy"
    except LockBusy as e:
        print(e, file=sys.stderr)
        return 75


def cmd_fts(args) -> int:
    """Rebuild the full-text index of the live generation; 75 when the lock is held."""
    dest_root = resolve_dest(args.dest)
    try:
        with ingest_lock(dest_root):
            db_path = dest_root / "transcripts.db"
            version = 0
            if db_path.exists():
                conn = sqlite3.connect(db_path, timeout=5.0)
                version = conn.execute("PRAGMA user_version").fetchone()[0]
                conn.close()
            if version < len(MIGRATIONS):
                # Opening would create or migrate the live file in place; ingest
                # builds a new generation instead.
                print("the index needs a full build first; run: transcripts.py ingest",
                      file=sys.stderr)
                return 1
            build_fts(dest_root)
            return 0
    except LockBusy as e:
        print(e, file=sys.stderr)
        return 75


def cmd_coverage(args) -> int:
    """Parse every raw file, writing nothing, and print each shape with its count and its
    COVERAGE status; 1 when a shape is unknown."""
    dest_root = resolve_dest(args.dest)
    totals: Counter = Counter()
    for harness, path in iter_raw_files(dest_root):
        try:
            parsed = PARSERS[harness](path, path.relative_to(dest_root).as_posix())
        except Exception as e:  # the same files ingest records as errors
            print(f"error: {path}: {e!r}", file=sys.stderr)
            continue
        for shape, n in parsed.shapes.items():
            totals[(harness, shape)] += n
    unknown = 0
    for (harness, shape), n in sorted(totals.items()):
        status = COVERAGE[harness].get(shape, "UNKNOWN")
        unknown += status == "UNKNOWN"
        print(f"{harness}\t{shape}\t{n}\t{status}")
    return 1 if unknown else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Export agent transcripts on-device and index them."
    )
    sub = ap.add_subparsers(dest="command", required=True)

    p_export = sub.add_parser("export", help="copy raw transcripts into the cache")
    p_export.add_argument("harness", choices=list(HARNESSES))
    p_export.add_argument(
        "--dest", help="cache root (default $AGENT_TRANSCRIPT_DIR or the user cache dir)"
    )
    p_export.add_argument(
        "--dry-run", action="store_true", help="plan only, write nothing"
    )
    p_export.add_argument(
        "--json", action="store_true", help="also emit the manifest JSON to stdout"
    )
    p_export.set_defaults(func=cmd_export)

    p_ingest = sub.add_parser("ingest", help="build or refresh the sqlite index")
    p_ingest.add_argument("--dest", help="cache root")
    p_ingest.add_argument(
        "--rebuild",
        action="store_true",
        help="reparse everything into a new generation, then swap it in",
    )
    p_ingest.set_defaults(func=cmd_ingest)

    p_refresh = sub.add_parser(
        "refresh", help="export every harness, then build or refresh the index"
    )
    p_refresh.add_argument("--dest", help="cache root")
    p_refresh.add_argument(
        "--dry-run", action="store_true", help="plan the exports only, write nothing"
    )
    p_refresh.set_defaults(func=cmd_refresh, rebuild=False)

    p_stats = sub.add_parser("stats", help="summarize the cache and the index")
    p_stats.add_argument("--dest", help="cache root")
    p_stats.set_defaults(func=cmd_stats)

    p_annotate = sub.add_parser(
        "annotate", help="flag standing-instruction boilerplate as `injected`"
    )
    p_annotate.add_argument("--dest", help="cache root")
    p_annotate.add_argument(
        "--min-sessions",
        type=int,
        default=3,
        help="distinct sessions a normalized text must appear in to be flagged (default 3)",
    )
    p_annotate.add_argument(
        "--exclude-role",
        action="append",
        default=None,
        help="role the duplicate detector never flags (repeatable; default tool_result)",
    )
    p_annotate.set_defaults(func=cmd_annotate)

    p_fts = sub.add_parser("fts", help="rebuild the full-text index in one pass")
    p_fts.add_argument("--dest", help="cache root")
    p_fts.set_defaults(func=cmd_fts)

    p_coverage = sub.add_parser(
        "coverage", help="list every record shape in the cache and whether it is parsed"
    )
    p_coverage.add_argument("--dest", help="cache root")
    p_coverage.set_defaults(func=cmd_coverage)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
