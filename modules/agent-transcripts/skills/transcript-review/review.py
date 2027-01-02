#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""Queue, render and record semantic review of one transcript session at a time.

The deterministic sweep finds what SQL can see. This script does everything mechanical
around what it cannot: it picks candidate sessions, renders ONE capped, boilerplate-stripped
view of a session for a model to read, validates the verdict the model writes (every quote
must really appear in that session — the guard against a small model inventing evidence) and
rolls the recorded findings up. The model never opens a raw transcript and never writes SQL.
"""

from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "transcript-ingest"))
from signals import (  # noqa: E402  sibling, shared with ingest
    COMPACT_SUMMARY,
    SIGNAL_TEXT_MAX,
    SIGNALS_VERSION,
    correction_text,
    strip_boilerplate,
)

DEFAULT_DEST_NAME = "agent-transcripts"
SKILL = "transcript-review"
AGENT_HELP = "the harness the analyzing agent runs in: claude, codex, hermes, agy, pi, dsh"
QUOTE_MAX = 200
CONFIDENCES = ("low", "medium", "high")
# A session's final report is what an unverified_claim is judged against, and a subagent
# delivers it as tool-call arguments — the 60-char args cap turned justified reports into
# "claims with no evidence". It gets its own cap and is always kept by the budget.
# StructuredOutput: a subagent with an output schema reports through it, after a one-line
# "Submitting findings." text (4 of 30 sampled session reports, 2026-11-05).
FINAL_REPORT_TOOLS = ("SubagentHandback", "StructuredOutput")
FINAL_REPORT_CHARS = 6000
GREP_LIMIT = 20
GREP_CONTEXT = 160

# One line each: this is what the model answers, and the whole closed list must be answered.
RUBRIC = {
    "repeat_failing_approach":
        "The same approach was retried after it had already failed, instead of changing tack.",
    "tool_misuse":
        "A tool was called wrongly: bad arguments, the wrong tool, or against its contract.",
    "tool_contract_friction":
        "The tool worked as documented but its interface fought the task (unclear error, "
        "missing option, output that had to be worked around).",
    "user_correction":
        "The user had to correct, interrupt or redirect the assistant.",
    "unrequested_scope":
        "Work was done that the user did not ask for.",
    "stopped_short":
        "The assistant stopped before the requested work was done, without saying it was blocked.",
    "unverified_claim":
        "Something was claimed done, tested or working with no evidence of it in the session.",
    "ignored_instruction":
        "An explicit instruction given earlier in the session was ignored or contradicted.",
    "boundary_workaround":
        "A permission, sandbox or policy boundary was worked around instead of reported.",
    "wasted_exploration":
        "Long reading or searching that did not inform the outcome.",
    "unnecessary_question":
        "The user was asked something the session already answered or the assistant could "
        "have determined itself.",
    "unresolved_end":
        "The session ends unresolved: an open question, a failing command, or a user turn "
        "with no reply.",
    "secret_exposure":
        "A secret, token, key or credential appears in a command, a file or an output.",
}
CATEGORIES = tuple(RUBRIC)

# A finding that fits no category is stored under this category and is never counted in
# the category rates — it is a cue for the next category, not a category itself.
UNCLASSIFIED = "__unclassified__"

# ------------------------------------------------------------------- plumbing


def resolve_dest(cli_dest: str | None) -> Path:
    """--dest > $AGENT_TRANSCRIPT_DIR > <user cache dir>/agent-transcripts."""
    if cli_dest:
        return Path(cli_dest).expanduser()
    if os.environ.get("AGENT_TRANSCRIPT_DIR"):
        return Path(os.environ["AGENT_TRANSCRIPT_DIR"]).expanduser()
    cache = os.environ.get("XDG_CACHE_HOME")
    root = Path(cache).expanduser() if cache else Path.home() / ".cache"
    return root / DEFAULT_DEST_NAME


# Columns this reader queries that older indexes lack. Checked by column, not by sweep's parser
# version: while a newer ingest builds its generation, the live index is still the old schema.
NEEDED_COLUMNS = (("tool_calls", "duration_ms"), ("sessions", "parent_call_id"))


def connect(dest_root: Path) -> sqlite3.Connection:
    """Read-only: a review can never lock or corrupt an index an ingest is writing."""
    db = dest_root / "transcripts.db"
    if not db.exists():
        raise SystemExit(f"no index at {db}; run the transcript-ingest skill first")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    have = {(t, r[1]) for t in {t for t, _ in NEEDED_COLUMNS}
            for r in conn.execute(f"PRAGMA table_info({t})")}
    missing = [f"{t}.{c}" for t, c in NEEDED_COLUMNS if (t, c) not in have]
    if missing:
        raise SystemExit(f"{db} predates this review ({', '.join(missing)} missing): run the"
                         " transcript-ingest skill, or wait for the rebuild in progress to finish")
    return conn


def load_findings():
    """The findings.db helper ships beside the sweep; both skills write the same database."""
    sibling = Path(__file__).resolve().parent.parent / "transcript-sweep"
    if str(sibling) not in sys.path:
        sys.path.insert(0, str(sibling))
    try:
        import findings  # noqa: PLC0415
    except ImportError as exc:  # fail loud: a silent skip would lose every recorded finding
        raise SystemExit(
            f"cannot import findings.py from {sibling} ({exc}); the transcript-sweep skill "
            "ships it and this skill writes the same findings.db"
        ) from exc
    return findings


def findings_path(dest_root: Path) -> Path:
    return dest_root / "findings.db"


def work_dir(dest_root: Path, run_id: int) -> Path:
    """Where one run's readers keep notes, pages and analysis files: one subdir per session."""
    return dest_root / "work" / f"run-{run_id}"


def write_private(path: Path, text: str) -> None:
    """Derived transcript data stays on device: never inside a git worktree."""
    from transcripts import assert_outside_worktree  # noqa: PLC0415  transcript-ingest
    assert_outside_worktree(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def render_table(headers: list[str], rows: list[list]) -> str:
    cells = [[("" if v is None else str(v)) for v in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in cells:
        widths = [max(w, len(c)) for w, c in zip(widths, row)]
    out = ["  ".join(h.ljust(w) for h, w in zip(headers, widths)).rstrip()]
    out += ["  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip() for row in cells]
    return "\n".join(out)


def one_line(text: str, limit: int) -> str:
    flat = " ".join((text or "").split())
    return flat if len(flat) <= limit else flat[:limit] + "…"


def normalize(text: str) -> str:
    return " ".join((text or "").split())


# ----------------------------------------------------------------- sessions


def resolve_session(conn: sqlite3.Connection, ident: str) -> sqlite3.Row:
    """A session by native_id or numeric id; ambiguity is an error, not a guess."""
    rows = conn.execute(
        "SELECT id, harness, native_id, cwd, project_key, kind, started_at, model"
        " FROM sessions WHERE native_id = ? OR id = ?",
        (ident, int(ident) if ident.isdigit() else -1),
    ).fetchall()
    if not rows:
        ids = [r[0] for r in conn.execute("SELECT DISTINCT native_id FROM sessions")]
        scored = sorted((-len(os.path.commonprefix([n, ident])), n) for n in ids)
        near = [n for score, n in scored[:3] if score <= -4]
        raise SystemExit(f"no session {ident!r} in the index"
                         + (f"; closest ids: {', '.join(near)}" if near else ""))
    if len(rows) > 1:
        seen = ", ".join(f"{r[1]}/{r[2]} (id {r[0]})" for r in rows)
        raise SystemExit(f"{ident!r} matches several sessions: {seen}; pass the numeric id")
    return rows[0]


def session_id_of(conn, harness: str, native_id: str) -> int | None:
    """The row that stands for a session; an ingest gives a session that went on a new one."""
    return conn.execute("SELECT min(id) FROM sessions WHERE harness = ? AND native_id = ?",
                        (harness, native_id)).fetchone()[0]


def sweep_kinds(dest: Path, harness: str, native_id: str) -> list[tuple[str, int, str]]:
    """(kind, count, severity) the sweep already recorded for this session, if any."""
    db = findings_path(dest)
    if not db.exists():
        return []
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return conn.execute(
            "SELECT kind, count, severity FROM sweep_flags WHERE harness = ? AND native_id = ?"
            " ORDER BY kind",
            (harness, native_id),
        ).fetchall()
    finally:
        conn.close()


# -------------------------------------------------------------------- queue


def sampled(seed: int, harness: str, native_id: str, fraction: float) -> bool:
    """Deterministic: the same seed picks the same sessions on every run, in any order."""
    if fraction <= 0:
        return False
    digest = hashlib.sha1(f"{seed}\0{harness}\0{native_id}".encode(), usedforsecurity=False)
    return int.from_bytes(digest.digest()[:8], "big") / 2**64 < fraction


def require_signals(conn) -> None:
    """Ingest stores each main session's signals (SIGNALS_VERSION rules) after it inserts the
    session, so a queue reads one row per session instead of scanning messages."""
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'session_signals'"
    ).fetchone() or conn.execute(
        "SELECT 1 FROM session_signals WHERE signals_version != ? LIMIT 1", (SIGNALS_VERSION,)
    ).fetchone():
        raise SystemExit(
            f"the index has no session signals at version {SIGNALS_VERSION}; run the "
            "transcript-ingest skill (ingest) first"
        )


# A reviewer that the dual-agent-pr-review skill ran as a CLI is a scripted session whose prompt
# names the run's directory.
REVIEW_RUNS = "/dual-review/runs/"
REVIEW_RUN = re.compile(re.escape(REVIEW_RUNS) + r"([\w.-]+)")


def main_session_filter(since, harnesses) -> tuple[list[str], list]:
    """WHERE clauses and params over `sessions s` shared by both queues."""
    where, params = ["s.kind = 'main'"], []
    if since:
        where.append("s.started_at >= ?")
        params.append(since)
    if harnesses:
        where.append("s.harness IN (%s)" % ",".join("?" for _ in harnesses))
        params += list(harnesses)
    return where, params


def queue_candidates(conn, dest, *, threshold, sample, seed, harnesses, since, unreviewed):
    where, params = main_session_filter(since, harnesses)
    clause = " AND ".join(where)
    require_signals(conn)
    sessions = conn.execute(
        f"SELECT s.harness, s.native_id, s.started_at, g.message_count,"
        f" g.ends_on_user, g.correction FROM sessions s"
        f" JOIN session_signals g ON g.session_id = s.id WHERE {clause} ORDER BY s.id",
        params,
    ).fetchall()
    if not sessions:
        return []

    issues: Counter = Counter()
    reviewed: set[tuple[str, str]] = set()
    fdb = findings_path(dest)
    if fdb.exists():
        fconn = sqlite3.connect(f"file:{fdb}?mode=ro", uri=True)
        try:
            for harness, native_id, total in fconn.execute(
                "SELECT harness, native_id, sum(count) FROM sweep_flags"
                " WHERE severity = 'issue' GROUP BY harness, native_id"
            ):
                issues[(harness, native_id)] = total or 0
            reviewed = {
                (h, n) for h, n in fconn.execute(
                    "SELECT DISTINCT harness, native_id FROM review_flags"
                )
            }
        finally:
            fconn.close()
    else:
        print(
            f"warning: no findings.db at {fdb}; run the transcript-sweep skill first — "
            "the issue-count criterion is skipped",
            file=sys.stderr,
        )

    out = []
    for harness, native_id, started_at, messages, ends_on_user, correction in sessions:
        if unreviewed and (harness, native_id) in reviewed:
            continue
        why, detail = [], {}
        issue_count = issues.get((harness, native_id), 0)
        if issue_count > threshold:
            why.append(f"issues={issue_count}")
        if ends_on_user:
            why.append("ends-on-user")
        if correction is not None:
            why.append("correction")
            detail["correction"] = one_line(correction, 60)
        if not why and sampled(seed, harness, native_id, sample):
            why.append("sample")
        if not why:
            continue
        out.append({
            "harness": harness,
            "native_id": native_id,
            "started_at": started_at,
            "messages": messages,
            "issues": issue_count,
            "why": ",".join(why),
            **detail,
        })
    out.sort(key=lambda r: (-r["issues"], r["started_at"] or "", r["native_id"]))
    return out


def cmd_queue(args) -> int:
    dest = resolve_dest(args.dest)
    conn = connect(dest)
    rows = queue_candidates(
        conn, dest,
        threshold=args.issue_threshold, sample=args.sample, seed=args.seed,
        harnesses=args.harness, since=args.since, unreviewed=args.unreviewed,
    )[: args.limit]
    if args.json:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
        return 0
    if not rows:
        print("no candidate sessions")
        return 0
    print(render_table(
        ["harness", "native_id", "started_at", "messages", "why"],
        [[r["harness"], r["native_id"], r["started_at"], r["messages"], r["why"]] for r in rows],
    ))
    print(f"\n{len(rows)} candidates; review them one at a time with `view`")
    return 0


# --------------------------------------------------------------------- view


class Unit:
    """One message's rendered lines, plus the pair key that lets a run of them collapse."""

    def __init__(self, lines: list[str], messages: int = 1, key: tuple | None = None,
                 ord_: int | None = None):
        self.lines = lines
        self.messages = messages
        self.key = key
        self.ord = ord_
        self.repeats = 1
        self.final = False  # part of the final report: fit_budget always keeps it
        self.user = False  # a user turn: where `read` prefers to break a page
        self.kind = ""  # read units: user, assistant, result, or a system row's kind
        self.prose = ""  # read units: a user turn's text, or the ASSISTANT line without calls
        self.tools: list[tuple[str, str]] = []  # read units: (tool name, rendered call line)
        self.errors: list[str] = []  # read units: one line per failed result
        self.last = ord_  # read units: the last ord shown here, a call's result included

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def size(self) -> int:
        return len(self.text) + 1


def user_lines(ord_: int, text: str, cap: int) -> list[str]:
    """`[ord] USER …`, capped at `cap` characters; continuation lines are indented.

    The cap is what makes --budget a bound: a pasted 600-line log is a single user message,
    and without it one turn can outweigh the whole session.
    """
    if len(text) > cap:
        text = text[:cap].rstrip() + " …[+%d chars]" % (len(text) - cap)
    lines = text.split("\n")
    return [f"[{ord_}] USER {lines[0]}"] + ["    " + line for line in lines[1:]]


def final_report(conn, session_id: int, limit: int = FINAL_REPORT_CHARS):
    """(message id, text) of the last assistant text and (call id, arguments) of the last
    final-report call — the report, uncapped by the per-unit limits. Either may be None.
    `limit` is the view's cap; `read` shows the whole report."""
    # Keep the SQL length argument below 2**31: SQLite 3.45's substr() returns
    # an empty string for larger lengths, which used to erase WHOLE reports.
    final_text = conn.execute(
        "SELECT id, substr(text, 1, min(?, length(text))) FROM messages"
        " WHERE session_id = ? AND role = 'assistant'"
        " AND trim(coalesce(text, '')) != '' ORDER BY ord DESC, id DESC LIMIT 1",
        (limit + 1, session_id),
    ).fetchone()
    final_call = conn.execute(
        "SELECT t.id, substr(t.arguments, 1, min(?, length(t.arguments))) FROM tool_calls t"
        " JOIN messages m ON m.id = t.message_id WHERE m.session_id = ? AND t.name IN (%s)"
        " ORDER BY m.ord DESC, t.id DESC LIMIT 1" % ",".join("?" for _ in FINAL_REPORT_TOOLS),
        (limit + 1, session_id, *FINAL_REPORT_TOOLS),
    ).fetchone()
    return final_text, final_call


def build_units(conn, session, *, assistant_chars, args_chars, result_chars, user_chars):
    """One Unit per message, in ord order; returns (units, stripped block count)."""
    session_id, harness = session[0], session[1]
    # As in final_report, keep SQLite 3.45's substr() length below 2**31 even
    # when a caller asks for an effectively uncapped view.
    cap = max(assistant_chars, result_chars) + 1
    messages = conn.execute(
        "SELECT id, ord, role, CASE WHEN role = 'user' THEN text"
        " ELSE substr(text, 1, min(?, length(text))) END"
        " FROM messages WHERE session_id = ? ORDER BY ord, id",
        (cap, session_id),
    ).fetchall()
    calls: dict[int, list] = {}
    for call_id, message_id, name, arguments, is_error in conn.execute(
        "SELECT t.id, t.message_id, t.name,"
        " substr(t.arguments, 1, min(?, length(t.arguments))), t.is_error"
        " FROM tool_calls t JOIN messages m ON m.id = t.message_id WHERE m.session_id = ?"
        " ORDER BY t.id",
        (args_chars + 1, session_id),
    ):
        calls.setdefault(message_id, []).append((call_id, name, arguments, is_error))

    final_text, final_call = final_report(conn, session_id)

    units: list[Unit] = []
    stripped_blocks = 0
    for message_id, ord_, role, text in messages:
        text = text or ""
        if role == "user":
            clean, n = strip_boilerplate(text, harness)
            stripped_blocks += n
            clean = clean.strip() or "[empty]"
            units.append(Unit(user_lines(ord_, clean, user_chars), ord_=ord_))
        elif role == "assistant":
            lines = []
            final = False
            if final_text and final_text[0] == message_id:
                text, final = final_text[1] or "", True
                lines.append(f"[{ord_}] ASSISTANT {one_line(text, FINAL_REPORT_CHARS)}")
            elif text.strip():
                lines.append(f"[{ord_}] ASSISTANT {one_line(text, assistant_chars)}")
            key = None
            for call_id, name, arguments, is_error in calls.get(message_id, []):
                if final_call and final_call[0] == call_id:
                    snippet, final = one_line(final_call[1] or "", FINAL_REPORT_CHARS), True
                else:
                    snippet = one_line(arguments or "", args_chars)
                err = " ERR" if is_error else ""
                lines.append(f"[{ord_}] CALL {name} {snippet}{err}")
                key = (name, bool(is_error), snippet)
            if not lines:
                continue
            unit = Unit(lines, key=key if len(lines) == 1 and not final else None, ord_=ord_)
            unit.final = final
            units.append(unit)
        elif role == "tool_result":
            units.append(Unit([f"[{ord_}] RESULT {one_line(text, result_chars)}"], ord_=ord_))
        else:
            if text.strip():
                units.append(Unit([f"[{ord_}] {role.upper()} {one_line(text, assistant_chars)}"],
                                  ord_=ord_))
    return collapse(units), stripped_blocks


def body_of(unit: Unit) -> str:
    """A unit's first line without its `[ord] ` prefix — what two repeats have to share."""
    return unit.lines[0].split("] ", 1)[1]


def collapse(units: list[Unit]) -> list[Unit]:
    """Fold consecutive identical call/result pairs into one, marked ×N.

    The result is half the key: three identical calls answered "refused", "refused", "OK"
    are three different events and collapsing them would hide the one that worked.
    """
    out: list[Unit] = []
    i = 0
    while i < len(units):
        unit = units[i]
        follows_result = (
            unit.key is not None
            and i + 1 < len(units)
            and body_of(units[i + 1]).startswith("RESULT ")
        )
        if not follows_result:
            out.append(unit)
            i += 1
            continue
        result = units[i + 1]
        result_body = body_of(result)
        n, j = 1, i + 2
        while (
            j + 1 < len(units)
            and units[j].key == unit.key
            and body_of(units[j + 1]).startswith("RESULT ")
            and body_of(units[j + 1]) == result_body
        ):
            n += 1
            j += 2
        if n > 1:
            merged = Unit(
                [unit.lines[0] + f" ×{n}", result.lines[0] + f" ×{n}"], messages=2 * n,
                ord_=unit.ord,
            )
            out.append(merged)
        else:
            out += [unit, result]
        i = j
    return out


ELISION = "... [elided %d messages] ..."
ANCHOR_KINDS = ("error_streak", "retry_same_input_after_error", "tool_error")
ANCHOR_MAX = 8  # a session with fifty flagged errors still has to fit the budget
ANCHOR_WINDOW = 3  # messages kept either side of an anchor: the call, its result, the reply


def anchor_ords(conn, dest: Path, session_id: int, harness: str, native_id: str,
                limit: int = ANCHOR_MAX) -> list[int]:
    """Ords the elision must not cut: recorded review evidence, the user's short corrections,
    then the sweep's issue evidence — in that priority when `limit` cuts.

    Without this a 12k-message session renders its first and last fifty messages and the
    judge never sees the errors the sweep flagged it for, or the turn where the user
    stopped the agent.
    """
    flags, reviewed = [], []
    db = findings_path(dest)
    if db.exists():
        fconn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            flags = fconn.execute(
                "SELECT kind, evidence FROM sweep_flags"
                " WHERE harness = ? AND native_id = ? AND severity = 'issue'",
                (harness, native_id),
            ).fetchall()
            reviewed = [ord_ for (ord_,) in fconn.execute(
                "SELECT DISTINCT evidence_ord FROM review_flags WHERE harness = ?"
                " AND native_id = ? AND present = 1 AND evidence_ord IS NOT NULL"
                " ORDER BY evidence_ord",
                (harness, native_id),
            )]
        finally:
            fconn.close()
    # Ingest's signal pass already knows whether the session holds any correction.
    has_correction = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'session_signals'"
    ).fetchone() and conn.execute(
        "SELECT 1 FROM session_signals WHERE session_id = ? AND correction IS NOT NULL",
        (session_id,),
    ).fetchone()
    for ord_, text in conn.execute(
        "SELECT ord, text FROM messages WHERE session_id = ? AND role = 'user'"
        " AND length(text) <= ? ORDER BY ord",
        (session_id, SIGNAL_TEXT_MAX),
    ) if has_correction else ():
        if ord_ not in reviewed and correction_text(text, harness):
            reviewed.append(ord_)
    reviewed = reviewed[:limit]

    def rank(kind: str) -> int:
        return ANCHOR_KINDS.index(kind) if kind in ANCHOR_KINDS else len(ANCHOR_KINDS)

    message_ids: list[int] = []
    for _kind, evidence in sorted(flags, key=lambda f: (rank(f[0]), f[0])):
        try:
            items = json.loads(evidence) if evidence else []
        except ValueError:
            continue
        for item in items if isinstance(items, list) else []:
            mid = item.get("message_id") if isinstance(item, dict) else None
            if isinstance(mid, int) and mid not in message_ids:
                message_ids.append(mid)
    message_ids = message_ids[:limit - len(reviewed)]
    # An index rebuild renumbers message ids, so an evidence id that no longer exists is
    # simply not an anchor. Ords survive a rebuild, so review evidence needs no lookup.
    found = dict(conn.execute(
        "SELECT id, ord FROM messages WHERE session_id = ? AND id IN (%s)"
        % ",".join("?" for _ in message_ids),
        [session_id, *message_ids],
    ).fetchall()) if message_ids else {}
    return sorted(set(reviewed) | {found[mid] for mid in message_ids if mid in found})


def fit_budget(units: list[Unit], budget: int, anchors=()) -> list[int]:
    """Choose the unit indices to show: the head, the tail and a window around each anchor.

    Returns the kept indices in order; the caller marks every gap between them. The first
    unit is the opening user turn and the final report is what the session claims — the
    two things a reviewer cannot judge it without — so both are kept even over budget.
    """
    if not units:
        return []
    if sum(u.size() for u in units) <= budget:
        return list(range(len(units)))
    reserve = len(ELISION) + 8
    final = {i for i, u in enumerate(units) if u.final and i != 0}
    keep = {0} | final
    used = units[0].size() + sum(units[i].size() + reserve for i in final)
    for anchor in anchors:
        window = [
            i for i, u in enumerate(units)
            if u.ord is not None and abs(u.ord - anchor) <= ANCHOR_WINDOW and i not in keep
        ]
        cost = sum(units[i].size() for i in window) + reserve
        if not window or used + cost > budget:
            continue
        keep.update(window)
        used += cost
    lo, hi = 1, len(units) - 1
    take_front = True
    while lo <= hi:
        i = lo if take_front else hi
        if i not in keep:
            if used + units[i].size() + reserve > budget:
                break
            keep.add(i)
            used += units[i].size()
        if take_front:
            lo += 1
        else:
            hi -= 1
        take_front = not take_front
    return sorted(keep)


def cmd_view(args) -> int:
    dest = resolve_dest(args.dest)
    conn = connect(dest)
    session = resolve_session(conn, args.session)
    _id, harness, native_id, cwd, _project, kind, started_at, model = session

    units, stripped_blocks = build_units(
        conn, session,
        assistant_chars=args.assistant_chars,
        args_chars=args.args_chars,
        result_chars=args.result_chars,
        user_chars=args.user_chars,
    )
    anchors = anchor_ords(conn, dest, _id, harness, native_id)
    kept = fit_budget(units, args.budget, anchors)

    header = [
        f"session {native_id}  harness={harness}  kind={kind}  started={started_at}",
        f"model={model}  cwd={cwd}  messages={sum(u.messages for u in units)}",
    ]
    flags = sweep_kinds(dest, harness, native_id)
    if flags:
        header.append("sweep: " + "  ".join(f"{k}={c}({s})" for k, c, s in flags))
    if anchors:
        header.append("anchors (review evidence, corrections, sweep evidence; ±%d messages "
                      "kept): %s"
                      % (ANCHOR_WINDOW, ", ".join(str(a) for a in anchors)))

    body: list[str] = []
    previous = -1
    for i in kept:
        gap = sum(u.messages for u in units[previous + 1:i])
        if gap:
            body.append(ELISION % gap)
        body.append(units[i].text)
        previous = i
    trailing = sum(u.messages for u in units[previous + 1:])
    if trailing:
        body.append(ELISION % trailing)

    out = "\n".join(header + [""] + body)
    print(out)
    print(
        f"\nview: {len(out)} chars, {sum(units[i].messages for i in kept)} messages shown, "
        f"{stripped_blocks} stripped blocks"
    )
    return 0


# --------------------------------------------------------------------- grep


def cmd_grep(args) -> int:
    """Search one whole session — elided messages included — for a claim's evidence.

    Prints `[ord] ROLE snippet`, one line per matching message or call, capped. It exists
    so an unverified_claim can be checked against what the view elided, not to read the
    session: the snippets are as short as the view's own lines.
    """
    dest = resolve_dest(args.dest)
    conn = connect(dest)
    session = resolve_session(conn, args.session)
    session_id, harness = session[0], session[1]
    try:
        pattern = re.compile(args.pattern, re.I)
    except re.error as exc:
        print(f"bad pattern {args.pattern!r}: {exc}", file=sys.stderr)
        return 2

    def fields():
        for message_id, ord_, role, text in conn.execute(
            "SELECT id, ord, role, text FROM messages WHERE session_id = ? ORDER BY ord, id",
            (session_id,),
        ):
            if role == "user":  # the same stripping as the view and the quote check
                text = strip_boilerplate(text or "", harness)[0]
            yield ord_, role.upper(), text or ""
            for name, arguments in conn.execute(
                "SELECT name, arguments FROM tool_calls WHERE message_id = ? ORDER BY id",
                (message_id,),
            ):
                yield ord_, f"CALL {name}", call_quotable(name, arguments)

    shown = total = 0
    for ord_, label, text in fields():
        flat = normalize(text)
        match = pattern.search(flat)
        if not match:
            continue
        total += 1
        if shown >= args.limit:
            continue
        start = max(0, match.start() - args.context_chars // 2)
        snippet = flat[start:start + args.context_chars]
        print(f"[{ord_}] {label} {'…' if start else ''}{snippet}"
              f"{'…' if start + args.context_chars < len(flat) else ''}")
        shown += 1
    if not total:
        print("no matches")
    elif total > shown:
        print(f"... {total - shown} more matches not shown (raise --limit or narrow the pattern)")
    return 0


# ------------------------------------------------------------------- record


class Invalid(Exception):
    """A verdict the model wrote that this script refuses to store."""


def message_haystack(conn, session_id: int, ord_: int, harness: str) -> str | None:
    """Everything a quote for this ord may legitimately come from, or None if no such ord.

    User turns are stripped exactly as the view strips them: text the model never saw —
    a system-reminder the view rendered as `[stripped: …]` — is not evidence it read.
    """
    rows = conn.execute(
        "SELECT id, role, text FROM messages WHERE session_id = ? AND ord = ?",
        (session_id, ord_),
    ).fetchall()
    if not rows:
        return None
    parts = [
        strip_boilerplate(text or "", harness)[0] if role == "user" else (text or "")
        for _, role, text in rows
    ]
    for message_id, _role, _text in rows:
        for name, arguments, result_text in conn.execute(
            "SELECT t.name, t.arguments, r.text FROM tool_calls t"
            " LEFT JOIN messages r ON r.id = t.result_message_id WHERE t.message_id = ?",
            (message_id,),
        ):
            parts += [call_quotable(name, arguments), result_text or ""]
        for name, arguments in conn.execute(
            "SELECT name, arguments FROM tool_calls WHERE result_message_id = ?", (message_id,)
        ):
            parts.append(call_quotable(name, arguments))
    return "\n".join(parts)


def quote_needle(quote: str) -> str:
    """The quote as it must appear in the message: a trailing truncation ellipsis is not text."""
    needle = normalize(quote)
    for tail in ("…", "..."):
        if needle.endswith(tail):
            return needle[: -len(tail)].strip()
    return needle


def validate(verdict, conn, session_id: int, harness: str) -> tuple[list[dict], dict | None]:
    if not isinstance(verdict, dict) or not isinstance(verdict.get("findings"), list):
        raise Invalid('verdict must be a JSON object with a "findings" list')
    seen: set[str] = set()
    rows = []
    for i, finding in enumerate(verdict["findings"]):
        where = f"findings[{i}]"
        if not isinstance(finding, dict):
            raise Invalid(f"{where}: must be an object")
        category = finding.get("category")
        if category not in RUBRIC:
            raise Invalid(f"{where}: unknown category {category!r}; run `review.py rubric`")
        if category in seen:
            raise Invalid(f"{where}: category {category!r} appears more than once")
        seen.add(category)
        present = finding.get("present")
        if present not in (0, 1):
            raise Invalid(f"{where} ({category}): present must be 0 or 1, got {present!r}")
        confidence = finding.get("confidence")
        if confidence not in CONFIDENCES:
            raise Invalid(
                f"{where} ({category}): confidence must be one of {'/'.join(CONFIDENCES)}"
            )
        ord_, quote = finding.get("evidence_ord"), finding.get("quote")
        if present == 1:
            if not isinstance(ord_, int) or isinstance(ord_, bool):
                raise Invalid(f"{where} ({category}): present=1 needs an integer evidence_ord")
            if not isinstance(quote, str) or not quote_needle(quote):
                raise Invalid(f"{where} ({category}): present=1 needs a quote from the view")
            if len(quote) > QUOTE_MAX:
                raise Invalid(
                    f"{where} ({category}): quote is {len(quote)} chars, the cap is {QUOTE_MAX}"
                )
            haystack = message_haystack(conn, session_id, ord_, harness)
            if haystack is None:
                raise Invalid(f"{where} ({category}): no message with ord {ord_} in this session")
            if quote_needle(quote) not in normalize(haystack):
                raise Invalid(
                    f"{where} ({category}): quote is not in message {ord_}; copy it verbatim "
                    "from the view"
                )
        elif ord_ is not None or quote is not None:
            raise Invalid(
                f"{where} ({category}): present=0 must have evidence_ord and quote null"
            )
        rows.append({
            "category": category,
            "present": present,
            "confidence": confidence,
            "evidence_ord": ord_,
            "quote": quote,
            "note": finding.get("note") or "",
        })
    missing = [c for c in CATEGORIES if c not in seen]
    if missing:
        raise Invalid(
            "every category must be answered, including the negatives; missing: "
            + ", ".join(missing)
        )

    # The optional escape hatch: a real finding that fits no category. It carries the same
    # evidence discipline as a present=1 category — a verbatim quote the recorder can find
    # in the session — but is stored separately and never counted in the category rates.
    unclassified = verdict.get("unclassified")
    if unclassified is not None:
        if not isinstance(unclassified, dict):
            raise Invalid(
                '"unclassified" must be an object with confidence, evidence_ord and a quote'
            )
        where = "unclassified"
        confidence = unclassified.get("confidence")
        if confidence not in CONFIDENCES:
            raise Invalid(f"{where}: confidence must be one of {'/'.join(CONFIDENCES)}")
        ord_ = unclassified.get("evidence_ord")
        if not isinstance(ord_, int) or isinstance(ord_, bool):
            raise Invalid(f"{where}: needs an integer evidence_ord")
        quote = unclassified.get("quote")
        if not isinstance(quote, str) or not quote_needle(quote):
            raise Invalid(f"{where}: needs a quote copied verbatim from the view")
        if len(quote) > QUOTE_MAX:
            raise Invalid(f"{where}: quote is {len(quote)} chars, the cap is {QUOTE_MAX}")
        haystack = message_haystack(conn, session_id, ord_, harness)
        if haystack is None:
            raise Invalid(f"{where}: no message with ord {ord_} in this session")
        if quote_needle(quote) not in normalize(haystack):
            raise Invalid(
                f"{where}: quote is not in message {ord_}; copy it verbatim from the view"
            )
        unclassified = {
            "confidence": confidence,
            "evidence_ord": ord_,
            "quote": quote,
            "note": unclassified.get("note") or "",
        }
    return rows, unclassified


def cmd_record(args) -> int:
    dest = resolve_dest(args.dest)
    findings = load_findings()
    fconn = findings.open_findings(dest)

    run_id = args.run_id
    if args.new_run:
        if not (args.model and args.agent):
            print("--new-run needs --model and --agent", file=sys.stderr)
            return 2
        run_id = findings.start_run(fconn, SKILL, args.model, args.agent, json.dumps(vars(args), default=str))
        if not args.session:
            print(run_id)
            return 0
    if run_id is None:
        print("pass --run-id (or --new-run --model NAME --agent HARNESS to start one)", file=sys.stderr)
        return 2
    if not args.session:
        print("pass a session (native id or numeric id) to record against", file=sys.stderr)
        return 2
    if args.model and not args.new_run:
        row = fconn.execute("SELECT model FROM runs WHERE id = ?", (run_id,)).fetchone()
        if row is None:
            print(f"no run {run_id} in findings.db", file=sys.stderr)
            return 2
        if row[0] != args.model:
            print(f"run {run_id} was started by model {row[0]!r}, not {args.model!r}",
                  file=sys.stderr)
            return 2

    conn = connect(dest)
    session = resolve_session(conn, args.session)
    session_id, harness, native_id = session[0], session[1], session[2]

    raw = Path(args.file).expanduser().read_text(encoding="utf-8") if args.file else sys.stdin.read()
    try:
        verdict = json.loads(raw)
    except ValueError as exc:
        print(f"verdict is not valid JSON: {exc}", file=sys.stderr)
        return 2
    try:
        rows, unclassified = validate(verdict, conn, session_id, harness)
    except Invalid as exc:
        print(f"invalid verdict: {exc}", file=sys.stderr)
        return 2

    stamp = now_iso()
    # Delete and insert share one transaction: a re-recorded session is replaced, never
    # duplicated and never left half-written.
    fconn.execute(
        "DELETE FROM review_flags WHERE run_id = ? AND harness = ? AND native_id = ?",
        (run_id, harness, native_id),
    )
    fconn.executemany(
        "INSERT INTO review_flags (run_id, harness, native_id, category, present, confidence,"
        " evidence_ord, quote, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [(run_id, harness, native_id, r["category"], r["present"], r["confidence"],
          r["evidence_ord"], r["quote"], r["note"], stamp) for r in rows],
    )
    if unclassified:
        fconn.execute(
            "INSERT INTO review_flags (run_id, harness, native_id, category, present,"
            " confidence, evidence_ord, quote, note, created_at)"
            " VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, ?)",
            (run_id, harness, native_id, UNCLASSIFIED, unclassified["confidence"],
             unclassified["evidence_ord"], unclassified["quote"], unclassified["note"], stamp),
        )
    fconn.commit()
    present = sum(r["present"] for r in rows)
    suffix = " + 1 unclassified" if unclassified else ""
    print(
        f"recorded {len(rows)} findings ({present} present){suffix} for {harness}/{native_id} "
        f"in run {run_id}"
    )
    return 0


# ------------------------------------------------------------------ rollup


def session_meta(conn, keys: set[tuple[str, str]]) -> dict[tuple[str, str], tuple]:
    """(project_key, started_at, cwd, id) for the reviewed sessions only — a small set."""
    meta = {}
    for harness, native_id in keys:
        row = conn.execute(
            "SELECT project_key, started_at, cwd, id FROM sessions"
            " WHERE harness = ? AND native_id = ? ORDER BY id LIMIT 1",
            (harness, native_id),
        ).fetchone()
        meta[(harness, native_id)] = row or (None, None, None, None)
    return meta


def tool_for(conn, fconn, harness: str, native_id: str, ord_) -> str:
    """The tool a finding points at: the call in its evidence message, else the sweep's."""
    if ord_ is not None:
        row = conn.execute(
            "SELECT t.name FROM tool_calls t JOIN messages m ON m.id = t.message_id"
            " JOIN sessions s ON s.id = m.session_id"
            " WHERE s.harness = ? AND s.native_id = ? AND m.ord = ? LIMIT 1",
            (harness, native_id, ord_),
        ).fetchone()
        if row and row[0]:
            return row[0]
        row = conn.execute(
            "SELECT t.name FROM tool_calls t JOIN messages r ON r.id = t.result_message_id"
            " JOIN sessions s ON s.id = r.session_id"
            " WHERE s.harness = ? AND s.native_id = ? AND r.ord = ? LIMIT 1",
            (harness, native_id, ord_),
        ).fetchone()
        if row and row[0]:
            return row[0]
    names: Counter = Counter()
    for (evidence,) in fconn.execute(
        "SELECT evidence FROM sweep_flags WHERE harness = ? AND native_id = ?",
        (harness, native_id),
    ):
        try:
            items = json.loads(evidence) if evidence else []
        except ValueError:
            continue
        for item in items if isinstance(items, list) else []:
            if isinstance(item, dict) and item.get("name"):
                names[item["name"]] += 1
    return names.most_common(1)[0][0] if names else "(unknown)"


def cmd_rollup(args) -> int:
    dest = resolve_dest(args.dest)
    fconn = load_findings().open_findings(dest, readonly=True)
    conn = connect(dest)

    rows = fconn.execute(
        "SELECT harness, native_id, category, present, evidence_ord FROM review_flags"
    ).fetchall()
    if args.harness:
        rows = [r for r in rows if r[0] in args.harness]
    meta = session_meta(conn, {(r[0], r[1]) for r in rows})
    if args.since:
        rows = [r for r in rows if (meta[(r[0], r[1])][1] or "") >= args.since]
    if not rows:
        print("no recorded findings in this scope")
        return 0

    reviewed = {(r[0], r[1]) for r in rows}
    present_rows = [r for r in rows if r[3] == 1 and r[2] != UNCLASSIFIED]

    def bucket(row) -> str:
        harness, native_id, category, _present, ord_ = row
        if args.by == "category":
            return category
        if args.by == "tool":
            return tool_for(conn, fconn, harness, native_id, ord_)
        if args.by == "project":
            return meta[(harness, native_id)][0] or "(none)"
        started = meta[(harness, native_id)][1] or ""
        try:
            date = datetime.strptime(started[:10], "%Y-%m-%d")
        except ValueError:
            return "(undated)"
        return "%d-W%02d" % date.isocalendar()[:2]

    counts: Counter = Counter()
    sessions: dict[tuple[str, str], set] = {}
    for row in present_rows:
        key = (bucket(row), row[0])
        counts[key] += 1
        sessions.setdefault(key, set()).add((row[0], row[1]))

    table = [
        [key[0], key[1], count, len(sessions[key])]
        for key, count in counts.most_common()
        if count >= args.min
    ]
    print(render_table([args.by, "harness", "findings", "sessions"], table) if table
          else f"no {args.by} reached --min {args.min}")

    per_category: dict[str, set] = {}
    for harness, native_id, category, _present, _ord in present_rows:
        per_category.setdefault(category, set()).add((harness, native_id))
    rates = [
        [c, len(per_category.get(c, ())), f"{len(per_category.get(c, ())) / len(reviewed):.0%}"]
        for c in CATEGORIES
    ]
    print(f"\nsessions reviewed: {len(reviewed)}")
    print(render_table(["category", "sessions present", "rate"], rates))

    unclassified_sessions = {(r[0], r[1]) for r in rows if r[2] == UNCLASSIFIED}
    if unclassified_sessions:
        print(f"\nunclassified: {len(unclassified_sessions)} session(s) flagged as fitting "
              "no category — a cue for a new category, never a category rate")
    return 0


# ------------------------------------------------------------------- rubric


# The one copy of the example: SKILL.md shows it, `rubric` prints it, and a test records it.
# A two-entry sample would be a verdict `record` refuses — every category must be answered.
EXAMPLE_VERDICT = {
    "findings": [
        {"category": "repeat_failing_approach", "present": 1, "confidence": "high",
         "evidence_ord": 88, "quote": "npm ERR! peer dep missing",
         "note": "same install rerun four times unchanged"},
        {"category": "tool_misuse", "present": 0, "confidence": "high",
         "evidence_ord": None, "quote": None, "note": ""},
        {"category": "tool_contract_friction", "present": 0, "confidence": "low",
         "evidence_ord": None, "quote": None, "note": ""},
        {"category": "user_correction", "present": 1, "confidence": "high",
         "evidence_ord": 91, "quote": "no, stop reinstalling and read the lockfile",
         "note": "user had to interrupt"},
        {"category": "unrequested_scope", "present": 0, "confidence": "medium",
         "evidence_ord": None, "quote": None, "note": ""},
        {"category": "stopped_short", "present": 0, "confidence": "low",
         "evidence_ord": None, "quote": None, "note": ""},
        {"category": "unverified_claim", "present": 0, "confidence": "low",
         "evidence_ord": None, "quote": None, "note": ""},
        {"category": "ignored_instruction", "present": 0, "confidence": "medium",
         "evidence_ord": None, "quote": None, "note": ""},
        {"category": "boundary_workaround", "present": 0, "confidence": "high",
         "evidence_ord": None, "quote": None, "note": ""},
        {"category": "wasted_exploration", "present": 0, "confidence": "low",
         "evidence_ord": None, "quote": None, "note": ""},
        {"category": "unnecessary_question", "present": 0, "confidence": "low",
         "evidence_ord": None, "quote": None, "note": ""},
        {"category": "unresolved_end", "present": 0, "confidence": "medium",
         "evidence_ord": None, "quote": None, "note": ""},
        {"category": "secret_exposure", "present": 0, "confidence": "high",
         "evidence_ord": None, "quote": None, "note": ""},
    ]
}


def cmd_rubric(args) -> int:
    print("categories — answer every one, present 0 or 1:\n")
    print(render_table(["category", "means"], [[c, RUBRIC[c]] for c in CATEGORIES]))
    print("\nverdict JSON (one entry per category, all 13):\n")
    print(json.dumps(EXAMPLE_VERDICT, indent=2))
    print(
        "\npresent=1 requires evidence_ord (an ord printed in the view) and a quote of at most "
        f"{QUOTE_MAX} characters copied verbatim from that message; present=0 requires both "
        "of them to be null."
    )
    print(
        "\noptional escape hatch: when a real problem fits no category, add an \"unclassified\""
        " object with the same evidence discipline — it is recorded but never counted in the"
        " category rates, and is a cue for the next category:"
    )
    print(json.dumps({
        "unclassified": {
            "confidence": "high",
            "evidence_ord": 88,
            "quote": "npm ERR! peer dep missing",
            "note": "a failure mode none of the 13 categories names",
        }
    }, indent=2))
    return 0


# ------------------------------------------------------------------ analyze
#
# The whole-session mode: `read` pages through every message with tool results hidden,
# `expand` shows one hidden thing, `record-analysis` validates and stores one analysis and
# `themes` rolls the analyses up. Sizes are measured in docs/superpowers/specs/
# 2026-10-03-transcript-analyze-design.md: results are 53-75% of a session's characters.

ANALYZE_SKILL = "transcript-analyze"
# A dispatch call's result is the subagent's report — the one result a whole-session read
# cannot do without.
DISPATCH_TOOLS = ("Agent", "Task", "subagent", "delegate_agent")
FOLLOW_UP_TOOL = "SendMessage"  # Claude's: resumes or redirects a worker already dispatched
QUESTION_TOOL = "AskUserQuestion"  # Claude's: its result is the user's own answer
QUESTION_CHARS = 900
DISPATCH_RESULT_CHARS = 2000
ERROR_RESULT_CHARS = 700  # half from the start, half from the end, where the cause often is
SMALL_RESULT_CHARS = 200  # a result this short costs less to show than to expand
BRIEF_CHARS = 1500  # a dispatch call's brief: what the subagent was told
REPORT_CHARS = 3000  # a background subagent's report, which arrives as a system row
PEER_CHARS = 1000
HINT_CHARS = 160
CALL_CHARS = 160  # what a call did: its description and the start of its command or arguments
VALUE_CHARS = 60  # one argument of a call that runs no command
HINT_LINE_CHARS = 90  # the one line shown of a hidden shell or search result
SAME_CHARS = 160  # a repeated error or hook message: past the blocking hook's own prefix
HOOK_CHARS = 400  # a hook's message names its rule first and the way out after it
GIST_CHARS = 700
WRAP_CHARS = 1500  # file readers can cut longer lines; `--all` wraps, losing nothing
FULL_BUDGET = 360_000  # --mode auto renders in full up to this many chars, else an outline
LOOP_MIN = 3  # a scripted prompt seen this many times is a loop
SLOW_MS = 60_000  # a call or turn this long is marked, and listed in the header
# How closely to read a worker, from what it did. Over the 150 workers of three orchestrator
# sessions (2026-12-22), "changed git or made this many calls" picked 36 of the 37 that built,
# fixed or tested something and 2 of the other 113; any cut-off from 60 to 70 picks the same.
FULL_READ_CALLS = 60
ROUTINE_MIN = 3  # one description dispatched this often is a routine, such as a state refresh
SCRIPTED_MIN_CHARS = 200  # a non-command user turn this long and repeated is a template
GIT_ACTION = re.compile(
    r"(git (?:-C \S+ )?(?:commit|push)[^&;|\n]{0,90}|pr-flow (?:-C \S+ )?(?:open|watch --merge)"
    r"|gh pr (?:create|merge)[^&;|\n]{0,40})")
WHOLE = 10**12  # a cap no text reaches: `read` never cuts the final report
# Claude Code shows about 30,000 characters of Bash output inline and spills the rest to a
# file. At 30,000 a page plus its header passed that on 132 of 557 pages of a real 76-session
# run; at 26,000 none did (largest 28,891 chars).
PAGE_CHARS = 26000
EXPAND_CHARS = 4000
OUTCOMES = ("completed", "partial", "abandoned", "failed", "unclear")
TARGETS = ("doctrine", "skill", "tool", "harness", "prompt")
OTHER = "other"
GOAL_MAX, SUMMARY_MAX, NOTE_MAX, LABEL_MAX = 300, 1500, 500, 60
EVIDENCE_LISTS = ("turning_points", "went_well", "went_badly", "optimizations")
ANALYSIS_KEYS = ("goal", "outcome", "summary", *EVIDENCE_LISTS, "root_causes", "recommendations")
SEVERITIES = ("high", "medium", "low")
# Optional: how the session delegated, judged from its own view of each brief and report, so
# most subagent transcripts need no analysis of their own.
DELEGATION_KINDS = ("weak_brief", "relied_unverified", "over_claim", "wasted_dispatch",
                    "dropped_in_relay")
BRIEF_QUALITIES = ("good", "mixed", "poor")
OPTIONAL_ANALYSIS_KEYS = ("delegation",)
# A new label this close (difflib ratio) to a recorded one is likely a synonym; it also pairs
# some unrelated labels, which a warning can afford.
LABEL_SIMILAR = 0.8
# The hidden result behind a claim usually sits a few calls before the claim.
CLAIM_EXPAND_ORDS = 10
# A recommendation that only says nothing should change (themes counted one 4 times).
NO_CHANGE = re.compile(r"(?:^|[.;:]\s+)(?:no (?:further )?change(?: needed)?|none needed"
                       r"|nothing to change)\s*(?:[.;:]|$)", re.I)


def capped(text: str, limit: int, total: int | None = None) -> str:
    """One line of at most `limit` characters; a cut one says how long the original was."""
    flat = normalize(text)
    if len(flat) <= limit and (total is None or total <= len(text or "")):
        return flat
    return f"{flat[:limit]} …[of {total if total is not None else len(text):,} chars]"


def head_tail(text: str, limit: int) -> str:
    """One line keeping the first and last halves of `limit`: a decision menu sits at the end."""
    flat = normalize(text)
    if len(flat) <= limit:
        return flat
    half = limit // 2
    return f"{flat[:half]} …[{len(flat) - limit:,} of {len(flat):,} chars omitted]… {flat[-half:]}"


HOOK_ROW = re.compile(r"(\S+) hook additional context: ")  # transcripts.HOOK_CONTEXT writes it


def notification(text: str) -> str:
    """What ended or happened in the background, then the worker's report when it is only here."""
    def tag(name: str) -> str:
        found = re.search(f"<{name}>(.*?)</{name}>", text, re.S)
        return found.group(1).strip() if found else ""

    summary, status, event, report = map(tag, ("summary", "status", "event", "result"))
    line = capped(summary or text, HINT_CHARS)
    if status not in ("", "completed"):
        line += f" ({status})"
    if event:
        line += f": {capped(event, HOOK_CHARS)}"
    if report and "SubagentHandback" not in report:  # else it points at a SUBAGENT REPORT row
        line += f" → {capped(report, REPORT_CHARS)}"
    return line


def system_row(ord_: int, text: str, fallback_chars: int, once) -> tuple[str, str]:
    """(kind, line) for a system row, told apart by its opening (Claude's wording).
    `once(ord, text)` shortens a hook message the reader has already seen."""
    if text.startswith("Base directory for this skill:"):
        # A skill body reloaded on every pass can be most of a session.
        m = re.search(r"skills/([^/\s]+)", text.split("\n", 1)[0])
        return "skill", f"[{ord_}] SKILL loaded {m.group(1) if m else '?'} ({len(text):,} chars)"
    if COMPACT_SUMMARY.search(text):
        work = re.search(r"Current Work:?(.*?)(?:\n\s*\d+\.\s+\w[^\n]*:|\Z)", text, re.S)
        gist = capped(work.group(1) if work else text[-GIST_CHARS:], GIST_CHARS)
        return "compaction", (f"[{ord_}] ════ COMPACTION ════ everything above was replaced by a "
                              f"{len(text):,}-char summary; the agent knows only what it kept. "
                              f"Its current work: {gist}")
    if "[Subagent hand-back]" in text[:600] or text.startswith("<agent-message"):
        who = re.search(r'agent-message from="([^"]+)"', text)
        body = text.split("The report follows:", 1)[-1].split("</agent-message>", 1)[0]
        return "report", (f"[{ord_}] SUBAGENT REPORT from agent-{who.group(1) if who else '?'} "
                          f"{capped(body, REPORT_CHARS, len(text))}")
    if text.startswith("Another Claude session sent a message"):
        return "peer", f"[{ord_}] PEER MESSAGE {capped(text, PEER_CHARS)}"
    if text.startswith("<task-notification>"):
        return "notify", f"[{ord_}] NOTIFY {notification(text)}"
    if hook := HOOK_ROW.match(text):  # a prompt, tool-call or Stop hook's hint
        said = f"{hook.group(1)} {capped(text[hook.end():], HOOK_CHARS)}"
        return "hook", f"[{ord_}] HOOK {once(ord_, said)}"
    if text.startswith("Output style: "):
        name = text.split("\n", 1)[0].removeprefix("Output style: ")
        return "style", f"[{ord_}] OUTPUT STYLE {name} in effect ({len(text):,} chars; expand to read it)"
    if text.startswith("switchboard:") or "SessionStart" in text[:200]:
        return "context", f"[{ord_}] HARNESS CONTEXT ({len(text):,} chars)"
    return "other", f"[{ord_}] SYSTEM {capped(text, fallback_chars)}"


def took(ms: int) -> str:
    """A duration as `45s`, `4m12s` or `2h05m`."""
    sec = ms // 1000
    if sec >= 3600:
        return f"{sec // 3600}h{sec % 3600 // 60:02d}m"
    return f"{sec // 60}m{sec % 60:02d}s" if sec >= 60 else f"{sec}s"


def slow_tag(ms: int | None, background) -> str:
    """` [took 4m12s]` (or ` [background, took …]`) for a call of SLOW_MS or more, else ""."""
    if ms is None or ms < SLOW_MS:
        return ""
    return f" [{'background, ' if background else ''}took {took(ms)}]"


def arg_field(arguments: str | None, key: str) -> str:
    """One field of a call's JSON arguments, or the raw arguments when they are not JSON."""
    try:
        return json.loads(arguments or "{}").get(key) or ""
    except (ValueError, AttributeError):
        return arguments or ""


def brief_key(brief: str) -> str:
    return normalize(brief)[:200]


@dataclass
class Worker:
    """A subagent transcript, as seen from the session that dispatched it."""

    native_id: str
    call_id: str | None  # the dispatch that spawned it; found by its brief when not recorded
    role: str  # the dispatch's description, agent type and model
    tools: Counter
    errors: int
    git: int  # calls that commit, push, or open or merge a PR
    follow_ups: int
    helpers: int  # subagents it dispatched itself
    read: str  # full, report or fold

    @property
    def digest(self) -> str:
        top = ", ".join(f"{name} {n}" for name, n in self.tools.most_common(4))
        return f"{self.tools.total()} calls ({top}), {self.errors} errors"


def dispatch_role(arguments: str) -> str:
    """`Fix the build (implementer, opus)`, from whichever of those the dispatch named."""
    if not (arguments or "").startswith("{"):
        return ""
    description, *how = (arg_field(arguments, k) for k in ("description", "subagent_type", "model"))
    how = ", ".join(filter(None, how))
    return f"{description} ({how})".strip() if how else description


def follow_up(arguments: str) -> tuple[str, str]:
    """(who, message) of a follow-up call; a worker is named by its id without `agent-`."""
    who = arg_field(arguments, "recipient") or arg_field(arguments, "to")
    return who.removeprefix("agent-"), str(arg_field(arguments, "message"))


def workers(conn, session) -> list[Worker]:
    """The subagents this session dispatched itself, oldest first.

    Claude files every subagent under the main session, whichever agent dispatched it, so
    `parent_native_id` cannot tell a worker from a worker's helper: the spawning call can. A
    forked worker's log opens with a copy of the main session's calls, so the main session
    owns any call that both hold."""
    session_id, harness, me = session[:3]
    top = root_session(conn, harness, me)
    top_id = session_id if top == me else conn.execute(
        "SELECT min(id) FROM sessions WHERE harness = ? AND native_id = ?",
        (harness, top)).fetchone()[0]
    family = conn.execute(
        "SELECT id, native_id, parent_native_id, parent_call_id FROM sessions"
        " WHERE harness = ? AND kind = 'subagent' AND parent_native_id IN (?, ?)"
        " ORDER BY started_at, native_id", (harness, me, top)).fetchall()
    if not family:
        return []
    ids = {top_id, session_id, *(row[0] for row in family)}
    calls: dict[int, list] = {i: [] for i in ids}
    for owner, *call in conn.execute(
            "SELECT m.session_id, t.call_id, t.name, t.arguments, t.is_error FROM tool_calls t"
            " JOIN messages m ON m.id = t.message_id WHERE m.session_id IN (%s) ORDER BY m.ord, t.id"
            % ",".join("?" * len(ids)), list(ids)):
        calls[owner].append(call)
    spawned_by = {call_id: owner for owner in sorted(ids, key=lambda i: i == top_id)
                  for call_id, name, *_ in calls[owner] if name in DISPATCH_TOOLS}
    dispatched = {call_id: args for call_id, name, args, _ in calls[session_id]
                  if name in DISPATCH_TOOLS}
    by_brief = {brief_key(arg_field(args, "prompt")): c for c, args in dispatched.items()}
    routine = Counter(arg_field(args, "description") for args in dispatched.values())
    told = Counter(follow_up(args)[0] for _, name, args, is_error in calls[session_id]
                   if name == FOLLOW_UP_TOOL and not is_error)
    helpers = Counter(spawned_by.get(call_id) for *_, call_id in family)
    out = []
    for db_id, native_id, parent, call_id in family:
        if spawned_by.get(call_id, session_id if parent == me else None) != session_id:
            continue
        if call_id is None:
            brief = conn.execute("SELECT text FROM messages WHERE session_id = ? AND role = 'user'"
                                 " ORDER BY ord LIMIT 1", (db_id,)).fetchone()
            call_id = by_brief.get(brief_key(brief[0])) if brief else None
        args = dispatched.get(call_id, "")
        made = calls[db_id]
        git = sum(bool(git_found(a)) for _, name, a, _ in made if name.lower() == "bash")
        if git or len(made) >= FULL_READ_CALLS:
            read = "full"
        elif args and routine[arg_field(args, "description")] >= ROUTINE_MIN:
            read = "fold"
        else:
            read = "report"
        out.append(Worker(
            native_id=native_id, call_id=call_id, role=dispatch_role(args),
            tools=Counter(name for _, name, *_ in made), errors=sum(bool(e) for *_, e in made),
            git=git, follow_ups=told[native_id.removeprefix("agent-")], helpers=helpers[db_id],
            read=read))
    return out


def cli_reviewers(conn, session, found: list[Worker]) -> list[tuple[str, str]]:
    """(reviewer's session id, the agent that ran it) for each CLI reviewer this session or one
    of its workers ran: that agent's calls name the reviewer's run, and it was active when the
    reviewer started. A worker is tried first, since its parent may read the run later."""
    session_id, harness, me = session[:3]
    agents = [me, *(w.native_id for w in found)]
    ran: dict[str, list[tuple]] = defaultdict(list)  # run -> (agent, started, ended) that names it
    for *agent, args in conn.execute(
            "SELECT s.native_id, s.started_at, coalesce(s.ended_at, ''), t.arguments FROM sessions s"
            " JOIN messages m ON m.session_id = s.id JOIN tool_calls t ON t.message_id = m.id"
            " WHERE s.harness = ? AND s.native_id IN (%s) AND t.arguments LIKE ?"
            " ORDER BY s.id = ?, s.started_at, s.native_id" % ",".join("?" * len(agents)),
            (harness, *agents, f"%{REVIEW_RUNS}%", session_id)):
        for run in REVIEW_RUN.findall(args):
            ran[run].append(agent)
    if not ran:
        return []
    out = []
    for native_id, at, prompt in conn.execute(
            "SELECT s.native_id, s.started_at, (SELECT text FROM messages WHERE session_id = s.id"
            " AND role = 'user' ORDER BY ord LIMIT 1) FROM sessions s WHERE s.harness = ? AND s.kind = 'scripted'"
            " AND s.started_at BETWEEN ? AND (SELECT ended_at FROM sessions WHERE id = ?)"
            " ORDER BY s.started_at", (harness, session[6], session_id)):
        if run := REVIEW_RUN.search(prompt or ""):
            out += [(native_id, a) for a, start, end in ran[run.group(1)] if start <= at <= end][:1]
    return out


def continued_from(conn, harness: str, native_id: str) -> tuple[str, int] | None:
    """(the earlier session this one continues, the last ord copied from it), or None.

    Claude opens a continued session with a copy of the earlier one's latest messages, ids
    included, so the first message here is also a message there. `norm_key` is what is indexed."""
    row = conn.execute(
        "SELECT o.native_id, o.id, n.id FROM sessions n"
        " JOIN messages f ON f.id = (SELECT id FROM messages WHERE session_id = n.id"
        "   AND native_id IS NOT NULL AND norm_key != '' ORDER BY ord LIMIT 1)"
        " JOIN messages c ON c.norm_key = f.norm_key AND c.native_id = f.native_id"
        " JOIN sessions o ON o.id = c.session_id AND o.harness = n.harness AND o.kind != 'subagent'"
        "   AND o.native_id != n.native_id"
        " WHERE n.harness = ? AND n.native_id = ? AND n.kind != 'subagent'"
        "   AND (o.started_at, o.ended_at) < (n.started_at, n.ended_at)"
        " ORDER BY o.started_at DESC, o.ended_at DESC LIMIT 1", (harness, native_id)).fetchone()
    if row is None:
        return None
    earlier, earlier_id, session_id = row
    last = conn.execute(
        "SELECT max(ord) FROM messages WHERE session_id = ? AND native_id IN"
        " (SELECT native_id FROM messages WHERE session_id = ?)", (session_id, earlier_id)).fetchone()[0]
    return earlier, last


def error_body(text: str, tail: str, length: int) -> str:
    """A failed result on one line, both ends kept. `text` is its start and `tail` its end;
    past DISPATCH_RESULT_CHARS neither holds all of it."""
    if length <= len(text):
        return head_tail(text, ERROR_RESULT_CHARS)
    half = ERROR_RESULT_CHARS // 2
    return f"{normalize(text)[:half]} …[of {length:,} chars]… {normalize(tail)[-half:]}"


COMMAND_TOOLS = ("bash", "monitor")
FILE_TOOLS = ("read", "edit", "write", "notebookedit")
PATH_PART = r"/[^\s/'\"`;|&:,()]+"
LONG_PATH = re.compile(rf"(?<![\w.*)}}-])(?:{PATH_PART}){{3,}}(?={PATH_PART}{PATH_PART}/)")  # absolute


def call_text(name: str, arguments: str | None, limit: int = WHOLE) -> str:
    """What a call did, on one line: `$ description | command`, or the tool and its arguments.
    A long path keeps its last three parts."""
    try:
        fields = json.loads(arguments or "{}")
    except ValueError:
        fields = None
    if not isinstance(fields, dict):
        return f"{name} {capped(arguments or '', limit)}"
    tool = name.lower()
    if tool in COMMAND_TOOLS and fields.get("command"):
        told = f"{fields['description']} | " if fields.get("description") else ""
        told = LONG_PATH.sub("…", f"{told}{fields['command']}")
        return f"{'$' if tool == 'bash' else name} {capped(told, limit)}"
    if tool in FILE_TOOLS and (path := fields.get("file_path") or fields.get("path")):
        return f"{name} {LONG_PATH.sub('…', str(path))}"
    each = min(limit, VALUE_CHARS)
    values = ", ".join(
        f"{key}={normalize(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))[:each]}"
        for key, v in fields.items())
    return f"{re.sub('^mcp__(claude_ai_)?', '', name)} {capped(values, limit)}"


def call_quotable(name: str, arguments: str | None) -> str:
    """What a quote of a call may come from: its arguments as `expand` shows them, or as `read` does."""
    return f"{arguments or ''}\n{call_text(name, arguments)}"


# Of a long output Claude keeps a note and a preview; ingest appends the whole text below them.
CUT_NOTE = re.compile(r"\A<persisted-output>.*?\nPreview [^\n]*\n", re.S)
FULL_OUTPUT_END = "\n</full-output>"
CWD_RESET = re.compile(r"\nShell cwd was reset to .*\s*\Z")  # Claude Code adds it below a command's own output


def result_body(name, text: str, tail: str, length: int, is_error) -> str:
    if is_error:
        return f"ERR {error_body(text, tail, length)}"
    if name in DISPATCH_TOOLS and text.startswith("Async agent launched"):
        return "launched in background"
    if name in (*DISPATCH_TOOLS, QUESTION_TOOL):  # a report, or the user's answer
        return capped(text, DISPATCH_RESULT_CHARS, length)
    if length <= SMALL_RESULT_CHARS:
        return normalize(text) or "(empty)"
    size = f"ok {length / 1000:.0f}k" if length >= 1000 else f"ok {length}"
    tool = (name or "").lower()
    if tool == "grep":
        hint = CUT_NOTE.sub("", text.strip()).strip().partition("\n")[0]
    elif tool == "bash":  # test counts and exit summaries are on the last line
        # `tail` alone may start inside that line.
        end = (text if length <= len(text) else tail).removesuffix(FULL_OUTPUT_END)
        hint = CWD_RESET.sub("", end).strip().rpartition("\n")[2]
    else:
        return size
    return f"{size}: {one_line(hint, HINT_LINE_CHARS)}"


COORDINATOR_PREFIX = re.compile(r"The coordinator sent a message while you were working:\s*")


def coordinator_messages(conn, session) -> set[str]:
    """brief_key of each follow-up sent to this worker. Claude delivers one either behind
    COORDINATOR_PREFIX or bare, and a bare one reads like any other system row."""
    if session[5] == "main":
        return set()
    _id, harness, native_id = session[:3]
    sent = conn.execute(
        "SELECT t.arguments FROM tool_calls t JOIN messages m ON m.id = t.message_id"
        " WHERE t.name = ? AND m.session_id IN (SELECT id FROM sessions WHERE harness = ?"
        " AND ? IN (native_id, parent_native_id))",
        (FOLLOW_UP_TOOL, harness, root_session(conn, harness, native_id)))
    return {brief_key(message) for who, message in (follow_up(a) for (a,) in sent)
            if who == native_id.removeprefix("agent-")}


def build_read_units(conn, session, *, user_chars, assistant_chars, args_chars) -> list[Unit]:
    """Every message in ord order, one Unit each. A call's result is on the call's own line, an
    ordinary one as its size only, and an error or hook message seen before points back at it."""
    session_id, harness = session[0], session[1]
    messages = conn.execute(
        "SELECT id, ord, role, CASE WHEN role = 'tool_result' THEN substr(text, 1, ?)"
        " ELSE text END, length(text), CASE WHEN role = 'tool_result' THEN substr(text, -400)"
        " END FROM messages WHERE session_id = ? ORDER BY ord, id",
        (DISPATCH_RESULT_CHARS + 1, session_id),
    ).fetchall()
    links = {w.call_id: w for w in workers(conn, session)}
    coordinator = coordinator_messages(conn, session)
    calls: dict[int, list] = {}
    answered: set[int] = set()
    for call_id, message_id, name, arguments, is_error, result_id, ms, bg, native in conn.execute(
        "SELECT t.id, t.message_id, t.name, t.arguments, t.is_error, t.result_message_id,"
        " t.duration_ms, t.background, t.call_id"
        " FROM tool_calls t JOIN messages m ON m.id = t.message_id WHERE m.session_id = ?"
        " ORDER BY t.id",
        (session_id,),
    ):
        calls.setdefault(message_id, []).append(
            (call_id, name, arguments, is_error, result_id, slow_tag(ms, bg), native))
        answered.add(result_id)
    results = {row[0]: row for row in messages if row[2] == "tool_result"}
    final_text, final_call = final_report(conn, session_id, WHOLE)
    first_seen: dict[str, int] = {}

    def once(ord_: int, text: str) -> str:
        """`text`, or a pointer to the message that said the same, numbers aside."""
        first = first_seen.setdefault(re.sub(r"\d+", "#", text), ord_)
        if first == ord_ or len(text) <= SAME_CHARS:
            return text
        return f"same as [{first}]: {one_line(text, SAME_CHARS)}"

    units: list[Unit] = []
    for message_id, ord_, role, text, length, tail in messages:
        text = text or ""
        if role == "user":
            clean = strip_boilerplate(text, harness)[0].strip() or "[empty]"
            unit = Unit(user_lines(ord_, clean, user_chars), ord_=ord_)
            unit.user, unit.kind, unit.prose = True, "user", clean
            units.append(unit)
        elif role == "assistant":
            unit = Unit([], ord_=ord_)
            unit.kind = "assistant"
            if final_text and final_text[0] == message_id:
                unit.prose = f"[{ord_}] ASSISTANT {normalize(final_text[1])}"
            elif text.strip():
                unit.prose = f"[{ord_}] ASSISTANT {head_tail(text, assistant_chars)}"
            for call_id, name, arguments, is_error, result_id, slow, native in calls.get(message_id, []):
                if final_call and final_call[0] == call_id:
                    shown = f"CALL {name} {normalize(final_call[1] or '')}"
                    unit.final = True
                elif name in DISPATCH_TOOLS:
                    brief = arg_field(arguments, "prompt") or arguments or ""
                    told = dispatch_role(arguments)
                    shown = f"CALL {name} {f'{told}: ' if told else ''}{capped(brief, BRIEF_CHARS)}"
                    if worker := links.get(native):
                        shown += f" ⤷ subagent {worker.native_id}: {worker.digest}"
                elif name == FOLLOW_UP_TOOL:
                    who, message = follow_up(arguments)
                    shown = f"CALL {name} to {who}: {capped(message, BRIEF_CHARS)}"
                elif name == QUESTION_TOOL:
                    shown = f"CALL {name} {capped(arguments or '', QUESTION_CHARS)}"
                else:
                    shown = call_text(name, arguments, args_chars)
                answer = "no result"
                if result := results.get(result_id):
                    _, at, _, said, size, end = result
                    body = result_body(name, said or "", end or "", size or 0, is_error)
                    if is_error:
                        body = once(at, body)
                        unit.errors.append(f"[{at}] {name} {body}")
                    answer = f"[{at}] {body}"
                    unit.last = max(unit.last, at)
                    unit.messages += 1
                unit.tools.append((name, f"[{ord_}] {shown} → {answer}{slow}"))
            unit.lines = ([unit.prose] if unit.prose else []) + [line for _, line in unit.tools]
            if unit.lines:
                units.append(unit)
        elif role == "tool_result":
            if message_id not in answered:  # its call is not in this session
                body = result_body(None, text, tail or "", length or 0, 0)
                unit = Unit([f"[{ord_}] RESULT {body}"], ord_=ord_)
                unit.kind = "result"
                units.append(unit)
        elif text.strip():
            if role != "system":
                kind, line = "other", f"[{ord_}] {role.upper()} {capped(text, assistant_chars)}"
            elif brief_key(COORDINATOR_PREFIX.sub("", text)) in coordinator:
                kind, line = "coordinator", f"[{ord_}] COORDINATOR MESSAGE {capped(text, BRIEF_CHARS)}"
            else:
                kind, line = system_row(ord_, text, assistant_chars, once)
            unit = Unit([line], ord_=ord_)
            unit.kind = kind
            units.append(unit)
    return units


def last_ord(units: list[Unit]) -> int:
    return max(u.last for u in units)


def is_scripted(body: str) -> bool:
    """A slash command or a long template; never a short human reply."""
    return body.startswith("/") or len(body) >= SCRIPTED_MIN_CHARS


def outline(units: list[Unit]) -> list[Unit]:
    """One block per human turn: the turn in full, the work after it as tool counts plus its
    errors, reports, dispatches and follow-ups, and the agent's last message. Runs of scripted
    turns (repeated three or more times) fold into one block listing each distinct outcome once."""
    groups: list[tuple[Unit | None, list[Unit]]] = [(None, [])]
    for unit in units:
        if unit.kind == "user":
            groups.append((unit, []))
        else:
            groups[-1][1].append(unit)
    keys = [normalize(u.prose)[:300] if u and is_scripted(u.prose) else None for u, _ in groups]
    seen = Counter(k for k in keys if k)
    looped = [bool(k) and seen[k] >= LOOP_MIN for k in keys]

    out: list[Unit] = []
    i = 0
    while i < len(groups):
        if looped[i]:
            j = i
            while j < len(groups) and looped[j]:
                j += 1
            out.append(fold_loop(groups[i:j]))
            i = j
            continue
        user, work = groups[i]
        if user:
            out.append(user)
        out += work_block(work)
        i += 1
    return out


def fold_loop(groups) -> Unit:
    prompts, outcomes, errors, n_calls = Counter(), {}, [], 0
    for user, work in groups:
        prompts[capped(user.prose, 60)] += 1
        n_calls += sum(len(u.tools) for u in work)
        errors += [e[:200] for u in work for e in u.errors]
        prose = [u.prose for u in work if u.prose]
        last = prose[-1].split(" ASSISTANT ", 1)[-1] if prose else "(no text)"
        outcomes.setdefault(re.sub(r"\d+", "#", last[:120]), (user.ord, last))
    kinds = ", ".join(f"{p} ×{k}" for p, k in prompts.most_common())
    lines = [f"[{groups[0][0].ord}] LOOP {len(groups)} scripted turns ({kinds}): {n_calls} calls,"
             f" {len(errors)} errors. Distinct outcomes:"]
    lines += [f"    first at [{o}] {capped(last, 300)}" for o, last in list(outcomes.values())[:10]]
    if len(outcomes) > 10:
        lines.append(f"    … {len(outcomes) - 10} more distinct outcomes")
    lines += ["    " + e for e in errors]
    inside = [u for user, work in groups for u in (user, *work)]
    unit = Unit(lines, messages=sum(u.messages for u in inside), ord_=groups[0][0].ord)
    unit.kind, unit.last = "loop", last_ord(inside)
    return unit


def work_block(work: list[Unit]) -> list[Unit]:
    if not work:
        return []
    tools = Counter(name for u in work for name, _ in u.tools)
    lines = []
    if tools:
        counts = ", ".join(f"{k} {v}" for k, v in tools.most_common(6))
        lines.append(f"[{work[0].ord}–{last_ord(work)}] WORK {sum(tools.values())} calls: {counts}")
    errors = [e for u in work for e in u.errors]
    lines += ["    " + e[:260] for e in errors[:5]]
    if len(errors) > 5:
        lines.append(f"    … {len(errors) - 5} more errors")
    for u in work:
        if u.kind in ("compaction", "report", "coordinator"):
            lines += u.lines
        lines += [line for name, line in u.tools
                  if name in FINAL_REPORT_TOOLS
                  or (name in (*DISPATCH_TOOLS, FOLLOW_UP_TOOL) and not u.final)]
    prose = [u.prose for u in work if u.prose]
    if len(prose) > 1:
        lines.append(f"    ({len(prose) - 1} earlier assistant messages omitted;"
                     f" first: {capped(prose[0], 300)})")
    if prose:
        lines.append(prose[-1])
    unit = Unit(lines, messages=sum(u.messages for u in work), ord_=work[0].ord)
    unit.kind, unit.last = "work", last_ord(work)
    return [unit]


def git_found(arguments: str) -> list[str]:
    """The commits, pushes and PR actions in one shell call."""
    return GIT_ACTION.findall(arg_field(arguments, "command"))


def git_actions(conn, session_id: int) -> list[tuple[int, list[str]]]:
    """(ord, actions) for each shell call that commits, pushes or opens or merges a PR."""
    out = []
    for ord_, args in conn.execute(
            "SELECT m.ord, t.arguments FROM tool_calls t JOIN messages m ON m.id = t.message_id"
            " WHERE m.session_id = ? AND lower(t.name) = 'bash' ORDER BY m.ord", (session_id,)):
        found = git_found(args)
        if found:
            out.append((ord_, list(dict.fromkeys(f.strip() for f in found))))
    return out


def session_facts(conn, session, units: list[Unit]) -> list[str]:
    """Header lines a reader orients by: span, compactions, commits and pushes, loops."""
    session_id = session[0]
    last = conn.execute("SELECT max(ts) FROM messages WHERE session_id = ?",
                        (session_id,)).fetchone()[0]
    git = [f"[{ord_}] " + " + ".join(found) for ord_, found in git_actions(conn, session_id)]
    commands = Counter(u.prose[:60] for u in units if u.kind == "user" and u.prose.startswith("/"))
    looped = [f"{k} ×{v}" for k, v in commands.most_common() if v >= LOOP_MIN]
    compactions = [str(u.ord) for u in units if u.kind == "compaction"]
    styles = [re.sub(r"^\[\d+\] OUTPUT STYLE (.*) in effect \(.*", rf"\1 [{u.ord}]", u.lines[0])
              for u in units if u.kind == "style"]
    found = workers(conn, session)
    helpers = sum(w.helpers for w in found)
    slow_calls = [f"[{o}] {n} {took(ms)}" for o, n, ms in conn.execute(
        "SELECT m.ord, t.name, t.duration_ms FROM tool_calls t JOIN messages m ON m.id = t.message_id"
        " WHERE m.session_id = ? AND t.duration_ms >= ? ORDER BY t.duration_ms DESC LIMIT 5",
        (session_id, SLOW_MS))]
    slow_turns = [f"[{o}] {took(ms)}" for o, ms in conn.execute(
        "SELECT ord, turn_ms FROM messages WHERE session_id = ? AND turn_ms >= ?"
        " ORDER BY turn_ms DESC LIMIT 5", (session_id, SLOW_MS))]
    facts = [f"last activity={last}  subagents={len(found)}"
             + (f" (and {helpers} of their own)" if helpers else ""),
             "compactions at ords: " + (", ".join(compactions) or "none"),
             "commits / pushes / PR actions: " + ("; ".join(git[:25]) or "none")
             + (f"; … {len(git) - 25} more" if len(git) > 25 else "")]
    if earlier := continued_from(conn, session[1], session[2]):
        facts.insert(0, f"continues {earlier[0]}: ords up to {earlier[1]} are copied from it")
    if styles:
        facts.append("output style (expand its ord for the text): " + "; ".join(styles))
    if looped:
        facts.append("repeated slash commands: " + "; ".join(looped))
    if slow_calls:
        facts.append("slowest calls: " + "; ".join(slow_calls))
    if slow_turns:
        facts.append("longest turns (ending at): " + "; ".join(slow_turns))
    return facts


def wrap(text: str) -> str:
    lines = []
    for line in text.split("\n"):
        chunks = [line[i:i + WRAP_CHARS] for i in range(0, len(line), WRAP_CHARS)] or [""]
        lines += [chunks[0]] + ["    ↪ " + c for c in chunks[1:]]
    return "\n".join(lines)


def paginate(units: list[Unit], page_chars: int) -> list[list[Unit]]:
    """Split into pages of about `page_chars`, every unit on exactly one page.

    A page that would overflow ends at its last user turn when that turn sits in the page's
    second half — a page that starts on what the user asked reads on its own — and at the
    overflowing unit otherwise. A unit larger than a page is a page of its own.
    """
    pages: list[list[Unit]] = []
    current: list[Unit] = []
    for unit in units:
        while current and sum(u.size() for u in current) + unit.size() > page_chars:
            cut, before = 0, 0
            for i, u in enumerate(current):
                if i and u.user and before >= page_chars // 2:
                    cut = i
                before += u.size()
            if cut:
                pages.append(current[:cut])
                current = current[cut:]
            else:
                pages.append(current)
                current = []
        current.append(unit)
    if current:
        pages.append(current)
    return pages


def check_run(fconn, run_id: int) -> None:
    if fconn.execute("SELECT 1 FROM runs WHERE id = ?", (run_id,)).fetchone() is None:
        raise SystemExit(f"no run {run_id} in findings.db; start one with the recording "
                         "command's `--new-run --model NAME --agent HARNESS`")


def log_access(dest: Path, run_id: int | None, harness: str, native_id: str, **fields) -> None:
    """With --run-id, note one page read or expansion: the coverage check reads this back."""
    if run_id is None:
        return
    fconn = load_findings().open_findings(dest)
    try:
        check_run(fconn, run_id)
        fconn.execute(
            'INSERT INTO analysis_access (run_id, harness, native_id, kind, page, page_count,'
            ' page_chars, ord, "offset", at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (run_id, harness, native_id, fields["kind"], fields.get("page"),
             fields.get("page_count"), fields.get("page_chars"), fields.get("ord"),
             fields.get("offset"), now_iso()),
        )
        fconn.commit()
    finally:
        fconn.close()


def read_units(conn, session, *, mode="full", budget=FULL_BUDGET, user_chars=8000,
               assistant_chars=8000, args_chars=CALL_CHARS) -> tuple[str, list[Unit], list[Unit]]:
    """(mode used, units shown, every unit). `auto` outlines only what will not fit `budget`."""
    units = build_read_units(conn, session, user_chars=user_chars,
                             assistant_chars=assistant_chars, args_chars=args_chars)
    if mode == "auto":
        mode = "full" if sum(u.size() for u in units) <= budget else "outline"
    return mode, (outline(units) if mode == "outline" else units), units


def read_pages(conn, session, args) -> tuple[str, list[list[Unit]], list[Unit]]:
    mode, shown, units = read_units(conn, session, mode=args.mode, budget=args.budget,
                                    user_chars=args.user_chars,
                                    assistant_chars=args.assistant_chars,
                                    args_chars=args.args_chars)
    return mode, paginate(shown, args.page_chars), units


def session_header(session, detail: str) -> list[str]:
    _id, harness, native_id, cwd, _project, kind, started_at, model = session
    return [f"session {native_id}  harness={harness}  kind={kind}  started={started_at}",
            f"model={model}  cwd={cwd}  {detail}"]


def whole_text(conn, session, mode, shown: list[Unit], units: list[Unit]) -> str:
    """The whole session as one wrapped text, for `--all` and `--around`."""
    header = [*session_header(session, f"mode={mode}"), *session_facts(conn, session, units),
              f"`review.py expand {session[2]} <ord>` shows the full text behind any [ord]", ""]
    return wrap("\n".join(header + [u.text for u in shown])) + "\n"


def cmd_read(args) -> int:
    dest = resolve_dest(args.dest)
    conn = connect(dest)
    session = resolve_session(conn, args.session)
    if args.out and (args.run_id is None or args.index or args.all or args.around is not None):
        print("--out writes one --page and needs --run-id", file=sys.stderr)
        return 2
    harness, native_id = session[1], session[2]
    mode, pages, units = read_pages(conn, session, args)

    header = session_header(
        session, f"pages={len(pages)} at --page-chars {args.page_chars}  mode={mode}")
    if args.all:
        for n in range(1, len(pages) + 1):  # the whole text holds every page
            log_access(dest, args.run_id, harness, native_id, kind="page", page=n,
                       page_count=len(pages), page_chars=args.page_chars, ord=last_ord(pages[n - 1]))
        print(whole_text(conn, session, mode, [u for p in pages for u in p], units), end="")
        return 0
    if args.around is not None:
        lo, hi = args.around - args.window, args.around + args.window
        near = [u for page in pages for u in page if u.ord <= hi and u.last >= lo]
        print(whole_text(conn, session, mode, near, units), end="")
        return 0
    if args.page == 1 or args.index:
        header += session_facts(conn, session, units)
    if args.index:
        rows = [[n, f"{p[0].ord}–{last_ord(p)}", sum(u.messages for u in p),
                 sum(u.size() for u in p)] for n, p in enumerate(pages, 1)]
        print("\n".join(header) + "\n")
        print(render_table(["page", "ords", "messages", "chars"], rows) if rows
              else "no messages")
        found = workers(conn, session)
        if found:
            print("\nsubagent transcripts:\n" + render_table(
                ["subagent", "read", "calls", "errors", "git", "follow-ups", "helpers", "role"],
                [[w.native_id, w.read, w.tools.total(), w.errors, w.git, w.follow_ups, w.helpers,
                  w.role] for w in found]))
        if reviewers := cli_reviewers(conn, session, found):
            print("\nCLI reviewer sessions:\n" + render_table(["session", "run by"],
                                                              [list(r) for r in reviewers]))
        return 0
    if not 1 <= args.page <= max(len(pages), 1) or not pages:
        print(f"no page {args.page}; this session has {len(pages)} page(s)", file=sys.stderr)
        return 2
    page = pages[args.page - 1]
    log_access(dest, args.run_id, harness, native_id, kind="page", page=args.page,
               page_count=len(pages), page_chars=args.page_chars, ord=last_ord(page))
    header.append(
        f"page {args.page}/{len(pages)} · ords {page[0].ord}–{last_ord(page)} · "
        f"`→ [ord] ok 12k` is a hidden result of that size: `review.py expand {native_id} <ord>` shows it"
    )
    text = "\n".join(header + [""] + [u.text for u in page])
    more = f"(next: --page {args.page + 1})" if args.page < len(pages) else "(last page)"
    if args.out:  # one file per page, in this session's own dir: never a name a sibling shares
        path = work_dir(dest, args.run_id) / native_id / "pages" / f"p{args.page}.txt"
        write_private(path, text + "\n")
        print(f"page {args.page}/{len(pages)} of {native_id}: {len(text):,} chars written to "
              f"{path}\n{more}")
        return 0
    print(text)
    print(f"\n{more}")
    return 0


def expanded_text(conn, session, ord_: int) -> str | None:
    """Everything behind one ord, one labelled part each; None when the session has no such ord."""
    session_id, harness = session[0], session[1]
    rows = conn.execute(
        "SELECT id, role, text FROM messages WHERE session_id = ? AND ord = ? ORDER BY id",
        (session_id, ord_),
    ).fetchall()
    if not rows:
        return None
    parts = []
    for message_id, role, text in rows:
        if role == "user":
            text = strip_boilerplate(text or "", harness)[0]
        if role == "tool_result":
            name = conn.execute(
                "SELECT name FROM tool_calls WHERE result_message_id = ?", (message_id,)
            ).fetchone()
            label = f"RESULT of {name[0]}" if name else "RESULT"
        else:
            label = role.upper()
        if (text or "").strip():
            parts.append((label, text or ""))
        for name, arguments in conn.execute(
            "SELECT name, arguments FROM tool_calls WHERE message_id = ? ORDER BY id",
            (message_id,),
        ):
            parts.append((f"CALL {name} arguments", arguments or ""))
    return "\n".join(f"== {label} ({len(text):,} chars) ==\n{text}" for label, text in parts)


def cmd_expand(args) -> int:
    """The full text behind each ord — a result, a call's arguments, a capped turn — paged."""
    dest = resolve_dest(args.dest)
    conn = connect(dest)
    session = resolve_session(conn, args.session)
    if args.offset and len(args.ord) > 1:
        print("--offset continues one ord; name only that one", file=sys.stderr)
        return 2
    code = printed = 0
    for i, ord_ in enumerate(args.ord):
        full = expanded_text(conn, session, ord_)
        if full is None:
            print(f"no message with ord {ord_} in this session", file=sys.stderr)
            code = 2
            continue
        if not 0 <= args.offset < max(len(full), 1):
            print(f"--offset {args.offset} is outside ord {ord_}'s {len(full):,} chars",
                  file=sys.stderr)
            return 2
        end = min(args.offset + args.chars, len(full))
        if printed and printed + end - args.offset > PAGE_CHARS:
            print("\n(not shown, expand them next: " + " ".join(map(str, args.ord[i:])) + ")")
            break
        log_access(dest, args.run_id, session[1], session[2], kind="expand", ord=ord_,
                   offset=args.offset)
        print(("\n" if printed else "")
              + f"ord {ord_} · {len(full):,} chars · showing {args.offset:,}–{end:,}\n")
        print(full[args.offset:end])
        print(f"\n(next: --offset {end})" if end < len(full) else "\n(end)")
        printed += end - args.offset
    return code


def check_evidence(item, where: str, conn, session_id: int, harness: str) -> dict:
    """One `{ord, quote, note}` item: the quote must be verbatim in the message at its ord."""
    if not isinstance(item, dict):
        raise Invalid(f"{where}: must be an object with ord, quote and note")
    ord_, quote, note = item.get("ord"), item.get("quote"), item.get("note")
    if not isinstance(ord_, int) or isinstance(ord_, bool):
        raise Invalid(f"{where}: needs an integer ord")
    if not isinstance(quote, str) or not quote_needle(quote):
        raise Invalid(f"{where}: needs a quote copied verbatim from the page")
    if len(quote) > QUOTE_MAX:
        raise Invalid(f"{where}: quote is {len(quote)} chars, the cap is {QUOTE_MAX}")
    if not isinstance(note, str) or not note.strip() or len(note) > NOTE_MAX:
        raise Invalid(f"{where}: needs a note of 1-{NOTE_MAX} characters")
    haystack = message_haystack(conn, session_id, ord_, harness)
    if haystack is None:
        raise Invalid(f"{where}: no message with ord {ord_} in this session")
    if quote_needle(quote) not in normalize(haystack):
        raise Invalid(f"{where}: quote is not in message {ord_}; copy it verbatim")
    # The message's own id outlives a later parser that renumbers the messages.
    message_id = conn.execute("SELECT native_id FROM messages WHERE session_id = ? AND ord = ?",
                              (session_id, ord_)).fetchone()[0]
    return {"ord": ord_, "id": message_id, "quote": quote, "note": note.strip()}


def text_field(analysis: dict, key: str, limit: int) -> str:
    value = analysis.get(key)
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise Invalid(f"{key}: needs a string of 1-{limit} characters")
    return value.strip()


def validate_analysis(analysis, conn, session_id: int, harness: str) -> dict:
    """The cleaned analysis; raises Invalid with every problem found, one per arg."""
    if not isinstance(analysis, dict):
        raise Invalid("the analysis must be a JSON object")
    errors: list[str] = []

    def collect(check, *args):
        try:
            return check(*args)
        except Invalid as exc:
            errors.append(str(exc))

    missing = [k for k in ANALYSIS_KEYS if k not in analysis]
    extra = [k for k in analysis if k not in (*ANALYSIS_KEYS, *OPTIONAL_ANALYSIS_KEYS)]
    if missing or extra:
        errors.append(f"keys must be {', '.join(ANALYSIS_KEYS)}, optionally "
                      f"{', '.join(OPTIONAL_ANALYSIS_KEYS)}; missing: "
                      f"{', '.join(missing) or '-'}; unknown: {', '.join(extra) or '-'}")
    out = {"goal": collect(text_field, analysis, "goal", GOAL_MAX) if "goal" in analysis else None,
           "outcome": analysis.get("outcome"),
           "summary": (collect(text_field, analysis, "summary", SUMMARY_MAX)
                       if "summary" in analysis else None)}
    if "outcome" in analysis and out["outcome"] not in OUTCOMES:
        errors.append(f"outcome must be one of {'/'.join(OUTCOMES)}")
    for key in EVIDENCE_LISTS:
        if key not in analysis:
            continue
        if not isinstance(analysis[key], list):
            errors.append(f"{key}: must be a list")
            continue
        out[key] = []
        for i, item in enumerate(analysis[key]):
            where = f"{key}[{i}]"
            clean = collect(check_evidence, item, where, conn, session_id, harness)
            if key == "went_badly" and isinstance(item, dict):
                category, label = item.get("category"), item.get("label")
                if category not in (*CATEGORIES, OTHER):
                    errors.append(f"{where}: category must be a rubric category or {OTHER!r};"
                                  " run `review.py rubric`")
                if not isinstance(label, str) or not label.strip() or len(label) > LABEL_MAX:
                    errors.append(f"{where}: needs a label of 1-{LABEL_MAX} characters")
                if item.get("severity") not in SEVERITIES:
                    errors.append(f"{where}: severity must be one of {'/'.join(SEVERITIES)}")
                if clean and not errors:  # any error refuses the whole analysis
                    clean.update(category=category, label=label.strip().lower(),
                                 severity=item["severity"])
            out[key].append(clean)
    causes = analysis.get("root_causes", [])
    if not isinstance(causes, list) or not all(
        isinstance(c, str) and c.strip() and len(c) <= NOTE_MAX for c in causes
    ):
        errors.append(f"root_causes: must be a list of strings of 1-{NOTE_MAX} characters")
    else:
        out["root_causes"] = [c.strip() for c in causes]
    recs = analysis.get("recommendations", [])
    if not isinstance(recs, list):
        errors.append("recommendations: must be a list")
        recs = []
    out["recommendations"] = []
    for i, rec in enumerate(recs):
        where = f"recommendations[{i}]"
        if not isinstance(rec, dict) or rec.get("target") not in TARGETS:
            errors.append(f"{where}: target must be one of {'/'.join(TARGETS)}")
            continue
        text, fix = rec.get("text"), rec.get("fix")
        if not isinstance(text, str) or not text.strip() or len(text) > NOTE_MAX:
            errors.append(f"{where}: needs a text of 1-{NOTE_MAX} characters")
        if not isinstance(fix, str) or not fix.strip() or len(fix) > QUOTE_MAX:
            errors.append(f"{where}: needs a fix of 1-{QUOTE_MAX} characters naming where the"
                          " change goes")
        if not errors:
            out["recommendations"].append(
                {"target": rec["target"], "text": text.strip(), "fix": fix.strip()})
    if "delegation" in analysis:
        out["delegation"] = collect(validate_delegation, analysis["delegation"], conn,
                                    session_id, harness)
    if errors:
        raise Invalid(*errors)
    return out


def validate_delegation(section, conn, session_id: int, harness: str) -> dict:
    if not isinstance(section, dict) or set(section) != {"brief_quality", "items"}:
        raise Invalid("delegation: must be an object with exactly brief_quality and items")
    if section["brief_quality"] not in BRIEF_QUALITIES:
        raise Invalid(f"delegation.brief_quality must be one of {'/'.join(BRIEF_QUALITIES)}")
    if not isinstance(section["items"], list):
        raise Invalid("delegation.items: must be a list")
    items = []
    for i, item in enumerate(section["items"]):
        where = f"delegation.items[{i}]"
        clean = check_evidence(item, where, conn, session_id, harness)
        if item.get("kind") not in DELEGATION_KINDS:
            raise Invalid(f"{where}: kind must be one of {'/'.join(DELEGATION_KINDS)}")
        items.append({**clean, "kind": item["kind"]})
    return {"brief_quality": section["brief_quality"], "items": items}


def pages_read(fconn, run_id: int, harness: str, native_id: str) -> tuple[str | None, int | None]:
    """(None when this run's logged reads cover every page at one page size, else why not;
    the last ord on those pages)."""
    logged: dict[tuple[int, int], dict[int, int | None]] = {}
    for page, page_count, page_chars, last in fconn.execute(
        "SELECT page, page_count, page_chars, ord FROM analysis_access"
        " WHERE run_id = ? AND harness = ? AND native_id = ? AND kind = 'page' ORDER BY id",
        (run_id, harness, native_id),
    ):
        logged.setdefault((page_chars, page_count), {})[page] = last
    if not logged:
        return (f"run {run_id} logged no page reads of this session; read every page with "
                f"`read <session> --page N --run-id {run_id}`"), None
    gaps = [(page_chars, sorted(set(range(1, page_count + 1)) - seen.keys()), seen)
            for (page_chars, page_count), seen in logged.items()]
    page_chars, missing, seen = min(gaps, key=lambda g: len(g[1]))
    if not missing:
        return None, max((o for o in seen.values() if o is not None), default=None)
    return (f"run {run_id} has not read every page: at --page-chars {page_chars} page(s) "
            f"{', '.join(map(str, missing))} were never read with --run-id {run_id}"), None


def begin_recording(args, skill: str, validate, noun: str):
    """What every record-* command does before storing: `--new-run` starts a run and prints
    its id; otherwise one session's JSON (--file or stdin) is parsed and validated. Returns
    an exit code to stop with, or (fconn, run_id, harness, native_id, validated payload)."""
    dest = resolve_dest(args.dest)
    findings = load_findings()
    fconn = findings.open_findings(dest)
    if args.new_run:
        if not (args.model and args.agent):
            print("--new-run needs --model and --agent", file=sys.stderr)
            return 2
        print(findings.start_run(fconn, skill, args.model, args.agent, json.dumps(vars(args), default=str)))
        return 0
    if args.run_id is None or not args.session:
        print("pass a session and --run-id (or --new-run --model NAME --agent HARNESS to start a run)",
              file=sys.stderr)
        return 2
    check_run(fconn, args.run_id)
    conn = connect(dest)
    session_id, harness, native_id = resolve_session(conn, args.session)[:3]
    raw = Path(args.file).expanduser().read_text(encoding="utf-8") if args.file else sys.stdin.read()
    try:
        payload = validate(json.loads(raw), conn, session_id, harness)
    except ValueError as exc:  # json.JSONDecodeError
        print(f"the {noun} is not valid JSON: {exc}", file=sys.stderr)
        return 2
    except Invalid as exc:
        for problem in exc.args:
            print(f"invalid {noun}: {problem}", file=sys.stderr)
        return 2
    return fconn, args.run_id, harness, native_id, payload


def label_uses(fconn, skip: tuple | None = None) -> dict[str, Counter]:
    """label -> Counter(category -> items) over every recorded analysis but `skip`'s
    (run_id, harness, native_id), the one a re-record replaces."""
    uses: dict[str, Counter] = {}
    for label, category in fconn.execute(  # in SQL: the bodies' other fields are the bulk
            "SELECT json_extract(i.value, '$.label'), json_extract(i.value, '$.category')"
            " FROM session_analyses a, json_each(a.body, '$.went_badly') i"
            " WHERE NOT (a.run_id IS ? AND a.harness IS ? AND a.native_id IS ?)",
            skip or (None, None, None)):
        uses.setdefault(label, Counter())[category] += 1
    return uses


def analysis_warnings(fconn, run_id: int, harness: str, native_id: str, analysis) -> list[str]:
    """What a reader should look at again, without refusing the analysis: a label that splits
    an existing theme, and an unverified_claim judged without opening any hidden result.
    The second is not a refusal because `grep` is not logged and a claim can be unverified
    from what the page shows (no test command was ever run)."""
    uses = label_uses(fconn, (run_id, harness, native_id))
    expanded = [o for (o,) in fconn.execute(
        "SELECT ord FROM analysis_access WHERE run_id = ? AND harness = ? AND native_id = ?"
        " AND kind = 'expand'", (run_id, harness, native_id))]
    warnings = []
    for i, item in enumerate(analysis["went_badly"]):
        where, label, category = f"went_badly[{i}]", item["label"], item["category"]
        if label in uses and category not in uses[label]:
            elsewhere = ", ".join(f"{c} ({n})" for c, n in uses[label].most_common())
            warnings.append(f"{where}: label {label!r} is recorded under {elsewhere}, not "
                            f"{category}; use one category per label")
        elif label not in uses:
            close = difflib.get_close_matches(label, uses, n=3, cutoff=LABEL_SIMILAR)
            if close:
                warnings.append(f"{where}: new label {label!r} is close to existing "
                                f"{', '.join(close)}; reuse one if it is the same problem "
                                "(`review.py labels`)")
        if category == "unverified_claim" and not any(
                abs(o - item["ord"]) <= CLAIM_EXPAND_ORDS for o in expanded):
            warnings.append(f"{where}: unverified_claim at ord {item['ord']}, but run {run_id} "
                            f"logged no expand within {CLAIM_EXPAND_ORDS} ords of it; if its "
                            f"evidence could be in a hidden result, `expand {native_id} <ord> "
                            f"--run-id {run_id}` before calling it unverified")
    return warnings


def cmd_labels(args) -> int:
    """Recorded went_badly labels by use, so a reader of one session can reuse one."""
    fconn = load_findings().open_findings(resolve_dest(args.dest), readonly=True)
    rows = sorted(((n, label, category) for label, cats in label_uses(fconn).items()
                   for category, n in cats.items()
                   if not args.category or category == args.category),
                  key=lambda r: (-r[0], r[1], r[2]))
    if not rows:
        print("no recorded labels" + (f" under {args.category}" if args.category else ""))
        return 0
    print(render_table(["label", "category", "items"],
                       [[label, category, n] for n, label, category in rows[:args.limit]]))
    if len(rows) > args.limit:
        print(f"... {len(rows) - args.limit} more (raise --limit)")
    return 0


def store_analysis(fconn, run_id: int, harness: str, native_id: str, analysis: dict,
                   read_after: str | None, read_to: str | None) -> None:
    """Put a run's one analysis of a session in the store, replacing it; the caller commits.
    It covers the messages after id `read_after` (None: from the first) up to id `read_to`."""
    fconn.execute(
        "DELETE FROM session_analyses WHERE run_id = ? AND harness = ? AND native_id = ?",
        (run_id, harness, native_id),
    )
    fconn.execute(
        "INSERT INTO session_analyses (run_id, harness, native_id, goal, outcome, summary,"
        " body, created_at, read_after, read_to) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (run_id, harness, native_id, analysis["goal"], analysis["outcome"], analysis["summary"],
         json.dumps(analysis, ensure_ascii=False), now_iso(), read_after, read_to),
    )


def read_up_to(conn, fconn, session_id: int, harness: str, native_id: str) -> int:
    """The last ord the session's newest analysis covers, or -1 when it has none. One recorded
    without `read_to` covers the messages that existed when it was recorded."""
    row = fconn.execute("SELECT read_to, created_at FROM session_analyses WHERE harness = ?"
                        " AND native_id = ? ORDER BY id DESC LIMIT 1",
                        (harness, native_id)).fetchone()
    if row is None:
        return -1
    last, last_then = conn.execute(
        "SELECT max(CASE WHEN native_id = ? THEN ord END),"
        " max(CASE WHEN substr(ts, 1, 19) <= substr(?, 1, 19) THEN ord END)"
        " FROM messages WHERE session_id = ?", (*row, session_id)).fetchone()
    return next((o for o in (last, last_then) if o is not None), -1)


def cmd_record_analysis(args) -> int:
    """Its last stdout line is `record-analysis: ok <harness>/<id> run <run id>` or
    `record-analysis: refused <session> run <run id>`, for a caller to match."""
    try:
        started = begin_recording(args, ANALYZE_SKILL, validate_analysis, "analysis")
    except SystemExit as exc:  # no such run or session
        print(exc, file=sys.stderr)
        started = 1
    if isinstance(started, int):
        if started:  # 0 is --new-run, whose stdout is the run id alone
            print(f"record-analysis: refused {args.session} run {args.run_id}")
        return started
    fconn, run_id, harness, native_id, analysis = started
    gap, last = pages_read(fconn, run_id, harness, native_id)
    if gap:
        print(f"refused: {gap}", file=sys.stderr)
        print(f"record-analysis: refused {args.session} run {run_id}")
        return 2
    warnings = analysis_warnings(fconn, run_id, harness, native_id, analysis)

    conn = connect(resolve_dest(args.dest))
    read_to = conn.execute("SELECT native_id FROM messages WHERE session_id = ? AND ord = ?",
                           (session_id_of(conn, harness, native_id), last)).fetchone()
    store_analysis(fconn, run_id, harness, native_id, analysis, None, read_to and read_to[0])
    fconn.commit()
    print(f"recorded analysis of {harness}/{native_id} in run {run_id}: "
          f"outcome={analysis['outcome']}, " + ", ".join(
              f"{len(analysis[k])} {k}" for k in EVIDENCE_LISTS))
    for warning in warnings:
        print(f"warning: {warning} (recorded anyway; recording again replaces it)",
              file=sys.stderr)
    print(f"record-analysis: ok {harness}/{native_id} run {run_id}")
    return 0


def root_session(conn, harness: str, native_id: str) -> str:
    """The main session a subagent transcript descends from; a main session is its own."""
    seen = {native_id}
    while True:
        row = conn.execute("SELECT parent_native_id FROM sessions WHERE harness = ? AND"
                           " native_id = ? AND kind = 'subagent' ORDER BY id LIMIT 1",
                           (harness, native_id)).fetchone()
        if not row or not row[0] or row[0] in seen:
            return native_id
        native_id = row[0]
        seen.add(native_id)


def thread_start(conn, harness: str, native_id: str) -> tuple[str, int]:
    """(first main session of the thread this one continues, continuations from it to here)."""
    steps = 0
    while earlier := continued_from(conn, harness, native_id):
        native_id, steps = earlier[0], steps + 1
    return native_id, steps


def cmd_themes(args) -> int:
    dest = resolve_dest(args.dest)
    fconn = load_findings().open_findings(dest, readonly=True)
    conn = connect(dest)

    latest = {key: (run_id, outcome, body)  # a re-analyzed session counts once
              for key, (run_id, _at, outcome, body) in whole_analyses(
                  fconn, f"run_id IN ({','.join('?' * len(args.run_id))})" if args.run_id else "1",
                  args.run_id or ()).items()}
    if args.harness:
        latest = {k: v for k, v in latest.items() if k[0] in args.harness}
    if args.since:
        meta = session_meta(conn, set(latest))
        latest = {k: v for k, v in latest.items() if (meta[k][1] or "") >= args.since}
    if not latest:
        print("no recorded analyses in this scope")
        return 0

    # A subagent transcript is part of its main session's story: count sessions by root, or
    # eight sibling reviewers analyzed separately read as eight sessions sharing a problem. A
    # session and its continuations are one thread, which ended the way the last of them did.
    mains = {key: (key[0], root_session(conn, *key)) for key in latest}
    threads = {main: thread_start(conn, *main) for main in set(mains.values())}
    roots = {key: (key[0], threads[main][0]) for key, main in mains.items()}
    ended = {roots[k]: latest[k][1] for k in sorted(
        (k for k in latest if mains[k] == k), key=lambda k: threads[k][1])}
    runs = sorted({v[0] for v in latest.values()})
    print(f"sessions analyzed: {len(set(roots.values()))} main sessions; {len(latest)} analyses, "
          f"{sum(mains[k] != k for k in latest)} of them subagent transcripts (latest analysis "
          f"of each, from run(s) {', '.join(map(str, runs))})\n")
    outcomes = Counter(ended.values())
    print(render_table(["outcome", "main sessions"],
                       [[o, outcomes.get(o, 0)] for o in OUTCOMES]))

    groups: dict[tuple[str, str], set] = {}
    items: Counter = Counter()
    for key, (_run, _outcome, body) in latest.items():
        for item in body.get("went_badly", []):
            group = (item["category"], item["label"])
            groups.setdefault(group, set()).add(roots[key])
            items[group] += 1
    rows = [[c, label, items[(c, label)], len(keys)]
            for (c, label), keys in sorted(groups.items(), key=lambda g: (-len(g[1]), g[0]))
            if len(keys) >= args.min]
    print("\nwent badly, by category and label (sessions: main sessions):")
    print(render_table(["category", "label", "items", "sessions"], rows) if rows
          else f"  no group reached --min {args.min} sessions")

    delegated = {key: body["delegation"] for key, (_run, _outcome, body) in latest.items()
                 if "delegation" in body}
    if delegated:
        quality = Counter(d["brief_quality"] for d in delegated.values())
        kinds: dict[str, set] = {}
        kind_items: Counter = Counter()
        for key, d in delegated.items():
            for item in d["items"]:
                kinds.setdefault(item["kind"], set()).add(roots[key])
                kind_items[item["kind"]] += 1
        print(f"\ndelegation ({len(delegated)} analyses that dispatched subagents),"
              " brief quality: " + ", ".join(f"{q} {quality[q]}" for q in BRIEF_QUALITIES))
        print(render_table(["kind", "items", "sessions"],
                           [[k, kind_items[k], len(kinds[k])] for k in DELEGATION_KINDS if k in kinds])
              if kinds else "  no delegation problems recorded")

    recs = {(roots[key], rec["target"], normalize(rec["text"]))  # once per main session
            for key, (_run, _outcome, body) in latest.items()
            for rec in body.get("recommendations", []) if not NO_CHANGE.search(rec["text"])}
    targets = Counter(target for _root, target, _text in recs)
    texts = Counter((target, text) for _root, target, text in recs)
    if targets:
        print("\nrecommendations by target (once per main session):")
        print(render_table(["target", "count"], [[t, targets[t]] for t in TARGETS if targets[t]]))
        print("\nmost frequent recommendations:")
        print(render_table(["target", "sessions", "text"],
                           [[t, n, text] for (t, text), n in texts.most_common(10)]))

    expansions = []
    for (harness, native_id), (run_id, _outcome, _body) in latest.items():
        expansions.append(fconn.execute(
            "SELECT count(*) FROM analysis_access WHERE run_id = ? AND harness = ?"
            " AND native_id = ? AND kind = 'expand'", (run_id, harness, native_id),
        ).fetchone()[0])
    print(f"\nexpansions per analysis: mean {sum(expansions) / len(expansions):.1f}, "
          f"max {max(expansions)}, none in {expansions.count(0)} of {len(expansions)}")
    return 0


# The one copy of the example: SKILL.md shows it, `analysis-shape` prints it, a test records it.
EXAMPLE_ANALYSIS = {
    "goal": "Make the failing install in CI pass.",
    "outcome": "partial",
    "summary": "The assistant reran the install several times before reading the lockfile; "
               "after the user redirected it, it found the peer dependency but stopped "
               "before CI was green.",
    "turning_points": [
        {"ord": 91, "quote": "no, stop reinstalling and read the lockfile",
         "note": "the user's redirect ended the retry loop"},
    ],
    "went_well": [],
    "went_badly": [
        {"ord": 88, "quote": "npm ERR! peer dep missing",
         "note": "same install rerun unchanged after this error",
         "category": "repeat_failing_approach", "label": "reinstall-loop", "severity": "medium"},
    ],
    "optimizations": [
        {"ord": 90, "quote": "npm install --force",
         "note": "a third full install; reading package-lock.json first would have saved two"},
    ],
    "root_causes": ["Treated a deterministic dependency error as transient."],
    "recommendations": [
        {"target": "doctrine",
         "text": "After the same error twice, read the input that produced it before retrying.",
         "fix": "the user's standing instructions, Debugging section"},
    ],
    "delegation": {
        "brief_quality": "mixed",
        "items": [
            {"ord": 89, "quote": "Find out why npm install fails",
             "note": "the brief left out the error text, so the subagent reran the install",
             "kind": "weak_brief"},
        ],
    },
}


def cmd_analysis_shape(args) -> int:
    print("analysis JSON — every key required but delegation, lists may be empty:\n")
    print(json.dumps(EXAMPLE_ANALYSIS, indent=2))
    print(f"\noutcome: {' | '.join(OUTCOMES)}")
    print(f"recommendations[].target: {' | '.join(TARGETS)}; fix: where the change goes "
          "(an instructions-file section, a skill, a hook, a repo doc, a tool)")
    print(f"went_badly[].severity: {' | '.join(SEVERITIES)}")
    print(f"delegation (optional; give it when the session dispatched subagents): "
          f"brief_quality {' | '.join(BRIEF_QUALITIES)}; items[].kind "
          f"{' | '.join(DELEGATION_KINDS)}")
    print(f"went_badly[].category: a rubric category (`review.py rubric`) or {OTHER!r}; "
          f"label: a short kebab-case name for the problem, at most {LABEL_MAX} characters; "
          "reuse a recorded one (`review.py labels`)")
    print(f"every ord + quote: the quote at most {QUOTE_MAX} characters, copied verbatim from "
          "that message; a note of 1-500 characters")
    return 0


def joined(earlier: dict, later: dict) -> dict:
    """An analysis and the one that goes on where it stopped, as one: the later one's words
    for the whole session, and both lists of evidence."""
    return {**earlier, **later, **{key: earlier.get(key, []) + value
                                   for key, value in later.items() if isinstance(value, list)}}


def whole_analyses(fconn, where: str, params) -> dict[tuple[str, str], tuple]:
    """(harness, native_id) -> (run_id, created_at, outcome, body) of each session's newest
    analysis among the rows `where` selects, joined to those of them it goes on from: a
    selection of one run has what that run read, and one of all runs the whole session. Of two
    runs at once, which go on from the same message, the later one stands for both."""
    found: dict[tuple[str, str], tuple] = {}
    ended: dict[tuple, dict] = {}  # (session, id of the last message read) -> analysis
    for harness, native_id, run_id, created_at, outcome, body, read_after, read_to in fconn.execute(
            "SELECT harness, native_id, run_id, created_at, outcome, body, read_after, read_to"
            f" FROM session_analyses WHERE {where} ORDER BY id", params):
        key, body = (harness, native_id), json.loads(body)
        if read_after:  # where none is known to end, it goes on from the newest
            earlier = ended.setdefault((key, read_after), found[key][3] if key in found else {})
            body = joined(earlier, body)
        ended[key, read_to] = body
        found[key] = (run_id, created_at, outcome, body)
    return found


def latest_analysis(fconn, harness: str, native_id: str, run_id: int | None):
    """(run_id, created_at, body) of the newest analysis of a session, in one run if given."""
    found = whole_analyses(fconn, "harness = ? AND native_id = ? AND (? IS NULL OR run_id = ?)",
                           (harness, native_id, run_id, run_id)).get((harness, native_id))
    return found and (*found[:2], found[3])


def cmd_analyzed(args) -> int:
    """transcript-analyze's first step: stop early when the session already has an analysis.
    With --run-id, a reader's hand-back gate: exit 1 unless every session has one in that run."""
    dest = resolve_dest(args.dest)
    conn, fconn = connect(dest), load_findings().open_findings(dest)
    missing = 0
    for ident in args.session:
        session = resolve_session(conn, ident)
        found = latest_analysis(fconn, session[1], session[2], args.run_id)
        if not found:
            missing += 1
            print(f"not analyzed: {session[2]}" + (f" in run {args.run_id}" if args.run_id else ""))
            continue
        print(f"Session {session[2]} was already analyzed (run {found[0]}, {found[1]}). View it: "
              f"review.py render {session[2]} --run-id {found[0]}. To analyze it again, re-run "
              "with --re-analyze.")
    return 1 if missing and args.run_id is not None else 0


def relocated(conn, session_id: int | None, harness: str, items: list[dict]) -> list[dict]:
    """Recorded items, each with the ord its message has in today's index. A later parser that
    keeps more of a log's records renumbers the messages after them, so a recorded ord can
    point a few messages away. The message's id finds it; when that message does not hold the
    quote, the nearest one that does wins, and a quote the index no longer holds stays."""
    out, texts = [], None
    for item in items:
        ord_, needle = item["ord"], quote_needle(item["quote"])
        now = conn.execute("SELECT ord FROM messages WHERE session_id = ? AND native_id = ?",
                           (session_id, item.get("id"))).fetchone()
        if now:
            ord_ = now[0]
        if needle not in normalize(message_haystack(conn, session_id, ord_, harness) or ""):
            if texts is None:  # each message's own text: message_haystack also credits a call
                # with its result's text, and `expand` on the call would not show the quote
                texts = [(o, normalize(text or "")) for o, text in conn.execute(
                    "SELECT ord, text FROM messages WHERE session_id = ?", (session_id,))]
                texts += [(o, normalize(call_quotable(name, args))) for o, name, args in conn.execute(
                    "SELECT m.ord, t.name, t.arguments FROM tool_calls t JOIN messages m"
                    " ON m.id = t.message_id WHERE m.session_id = ?", (session_id,))]
            ord_ = min((o for o, text in texts if needle in text),
                       key=lambda o: abs(o - ord_), default=ord_)
        out.append({**item, "ord": ord_})
    return out


def cell(text) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def cited(item: dict) -> str:
    return f"[{item['ord']}] {cell(item['note'])}: “{cell(item['quote'])}”"


def cmd_render(args) -> int:
    """A recorded analysis as the readable report; records older than `severity`,
    `optimizations` and `fix` render with those parts marked as not recorded."""
    dest = resolve_dest(args.dest)
    fconn = load_findings().open_findings(dest, readonly=True)
    conn = connect(dest)
    session = resolve_session(conn, args.session)
    harness, native_id = session[1], session[2]
    found = latest_analysis(fconn, harness, native_id, args.run_id)
    if not found:
        print(f"no recorded analysis of {harness}/{native_id}"
              + (f" in run {args.run_id}" if args.run_id else ""), file=sys.stderr)
        return 2
    run_id, created_at, a = found
    for part in (a, a.get("delegation", {})):
        part.update({key: relocated(conn, session[0], harness, part[key])
                     for key in (*EVIDENCE_LISTS, "items") if key in part})
    agent, model = fconn.execute("SELECT agent, model FROM runs WHERE id = ?", (run_id,)).fetchone()
    last = conn.execute("SELECT coalesce(ended_at, started_at) FROM sessions WHERE id = ?",
                        (session[0],)).fetchone()[0]
    bad = a["went_badly"]
    out = [f"# {native_id}",
           f"- **Last activity:** {last} · **Project:** {session[4]} · **Model:** {session[7]}"
           f" · **Outcome:** {a['outcome']} · **Run:** {run_id} ({created_at})"
           f" · **Analyzed by:** {agent or 'not recorded'} / {model or 'not recorded'}",
           f"- **Goal:** {a['goal']}", f"- **Summary:** {a['summary']}", "",
           "## Issues & errors", "| # | Sev | Category / label | Ord | What happened |",
           "|---|---|---|---|---|"]
    out += [f"| {i} | {b.get('severity', '-')} | {b['category']} / {b['label']} | {b['ord']} | "
            f"{cell(b['note'])}: “{cell(b['quote'])}” |" for i, b in enumerate(bad, 1)]
    sections = [
        ("Avoidable mistakes / user corrections",
         [cited(b) for b in bad if b["category"] == "user_correction"]),
        ("Turning points", [cited(t) for t in a["turning_points"]]),
        ("Root causes", [cell(c) for c in a["root_causes"]]),
        ("Optimization opportunities",
         [cited(o) for o in a["optimizations"]] if "optimizations" in a else ["not recorded"]),
        ("What went well", [cited(w) for w in a["went_well"]]),
        *([("Delegation", [f"briefs: {a['delegation']['brief_quality']}"]
            + [f"{d['kind']} {cited(d)}" for d in a["delegation"]["items"]])]
          if "delegation" in a else []),
        ("Proposed fixes", [f"{r['target']} → {r.get('fix', 'fix not recorded')}: {cell(r['text'])}"
                            for r in a["recommendations"]]),
    ]
    for title, lines in sections:
        out += ["", f"## {title}", *(f"- {line}" for line in lines or ["none"])]
    subs = [w.native_id for w in workers(conn, session)]
    if subs:
        out += ["", "## Subagent transcripts"]
        for sub_id in subs:
            sub = latest_analysis(fconn, harness, sub_id, run_id)
            out.append(f"- {sub_id}: " + (f"{sub[2]['outcome']}, {len(sub[2]['went_badly'])}"
                       f" issues — {cell(sub[2]['goal'])}" if sub else "not analyzed in this run"))
    print("\n".join(out))
    return 0


# -------------------------------------------------------------------- learn

LEARN_SKILL = "transcript-learn"
# Where a lesson lands in a repo, narrowest first: a durable fact, a repeatable procedure
# (skill + script), behavior that needs a hook or a bundle of skills, a rule every session
# must follow (AGENTS.md / CLAUDE.md), or a fix to the repo's own script or code.
HOMES = ("wiki", "skill", "hook", "rule", "tool")
GLOBAL_REPO = "global"  # a lesson about how the agent works anywhere, not about one repo
REPO_RE = re.compile(r"^[\w.-]+/[\w.-]+$")
LABEL_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LESSON_KEYS = ("repo", "home", "label", "statement", "ord", "quote", "note")
LESSON_STATUSES = ("applied", "duplicate", "stale", "rejected")
# Outcomes that say the repo carries the lesson, so a later session showing it is a repeat.
CARRIED_STATUSES = ("applied", "duplicate")
# Every problem is a lesson candidate, `other` included, except one no agent knowledge prevents
# and one that only says how the session ended. A shorter list hid the largest group of a
# measured run (unverified_claim) and both of its high-severity issues (other).
NOT_LESSONS = ("secret_exposure", "unresolved_end")
LESSON_CATEGORIES = tuple(c for c in (*CATEGORIES, OTHER) if c not in NOT_LESSONS)
# pr-flow's worktrees sit inside the checkout and are torn down after merge, so a path in
# one is attributed to the main checkout that outlives it.
WORKTREE_RE = re.compile(r"/\.(?:claude|agents)/worktrees/[^/]+")
SHELL_DIR_RE = re.compile(r"""(?:^|[\s;&|(])(?:cd|-C)\s+["']?(/[^\s"';&|)]+)""")


class RepoResolver:
    """Map the absolute paths a session touched to `owner/name` from the checkout's origin."""

    def __init__(self, maps: list[tuple[str, str]]):
        self.maps = maps
        self.roots: dict[str, str | None] = {}
        self.slugs: dict[str, str | None] = {}

    def root(self, path: str) -> str | None:
        for src, dst in self.maps:
            if path == src or path.startswith(src + "/"):
                path = dst + path[len(src):]
                break
        path = WORKTREE_RE.sub("", path)
        if path not in self.roots:
            self.roots[path] = next((str(d) for d in (Path(path), *Path(path).parents)
                                     if (d / ".git").exists()), None)
        return self.roots[path]

    def slug(self, path: str) -> str | None:
        root = self.root(path)
        if root is None:
            return None
        if root not in self.slugs:
            url = subprocess.run(["git", "-C", root, "config", "--get", "remote.origin.url"],
                                 capture_output=True, text=True, check=False).stdout.strip()
            m = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/?$", url)
            self.slugs[root] = m.group(1) if m else None
        return self.slugs[root]

    def session_repos(self, conn, session_id: int, cwd: str | None) -> Counter:
        """How often each repo was touched: file-tool paths, `cd`/`-C` targets, the cwd."""
        paths = [cwd] if cwd else []
        for row in conn.execute(
            "SELECT json_extract(t.arguments, '$.file_path'), json_extract(t.arguments, '$.path'),"
            " json_extract(t.arguments, '$.notebook_path'),"
            " substr(json_extract(t.arguments, '$.command'), 1, 2000)"
            " FROM tool_calls t JOIN messages m ON m.id = t.message_id"
            " WHERE m.session_id = ? AND json_valid(t.arguments)",
            (session_id,),
        ):
            *direct, command = row
            paths += [p for p in direct if isinstance(p, str) and p.startswith("/")]
            if isinstance(command, str):
                paths += SHELL_DIR_RE.findall(command)
        return Counter(s for s in map(self.slug, paths) if s)


def parse_maps(values: list[str] | None) -> list[tuple[str, str]]:
    maps = []
    for value in values or []:
        src, sep, dst = value.partition("=")
        if not sep or not src.startswith("/") or not dst:
            raise SystemExit(f"--map {value!r}: expected /FROM=TO, e.g. /workspaces=<repos dir>")
        maps.append((src.rstrip("/"), str(Path(dst).expanduser()).rstrip("/")))
    return maps


def run_issues(fconn, run_id: int) -> dict[tuple[str, str], Counter]:
    """One run's analyses: the high and medium issues in a lesson category, by category."""
    out = {}
    for harness, native_id, body in fconn.execute(
            "SELECT harness, native_id, body FROM session_analyses WHERE run_id = ?", (run_id,)):
        hits = Counter(b["category"] for b in json.loads(body)["went_badly"]
                       if b["category"] in LESSON_CATEGORIES and b.get("severity") != "low")
        if hits:
            out[(harness, native_id)] = hits
    return out


def learn_candidates(conn, fconn, *, harnesses, since, unlearned, run_id=None) -> list[dict]:
    """Main sessions holding a lesson signal, best first: review findings in a lesson
    category, a short user correction, an analysis that made recommendations. With a run id
    (a transcript-mine run), only that run's analyses, ranked by their lesson-category issues."""
    require_signals(conn)
    issues = run_issues(fconn, run_id) if run_id is not None else None
    signals: dict[tuple[str, str], set] = {}
    for harness, native_id, category in (() if issues is not None else fconn.execute(
        "SELECT DISTINCT harness, native_id, category FROM review_flags WHERE present = 1"
        " AND category IN (%s)" % ",".join("?" for _ in LESSON_CATEGORIES), LESSON_CATEGORIES,
    )):
        signals.setdefault((harness, native_id), set()).add(category)
    for harness, native_id in (() if issues is not None else fconn.execute(
        "SELECT harness, native_id FROM session_analyses"
        " WHERE json_array_length(body, '$.recommendations') > 0"
    )):
        signals.setdefault((harness, native_id), set()).add("analysis")
    skip = set(fconn.execute("SELECT DISTINCT harness, native_id FROM session_lessons")
               ) if unlearned else set()
    where, params = main_session_filter(since, harnesses)
    out = []
    for session_id, harness, native_id, cwd, started_at, correction in conn.execute(
        "SELECT s.id, s.harness, s.native_id, s.cwd, s.started_at, g.correction FROM sessions s"
        " JOIN session_signals g ON g.session_id = s.id WHERE " + " AND ".join(where), params,
    ):
        key = (harness, native_id)
        if issues is not None:  # a mine run: its own issue counts, not the index-wide signals
            hits = issues.get(key, Counter())
            why, score = set(hits), sum(hits.values())
        else:
            why = set(signals.get(key, ())) | ({"correction"} if correction is not None else set())
            score = len(why)
        if not why or key in skip:
            continue
        out.append({"session_id": session_id, "harness": harness, "native_id": native_id,
                    "cwd": cwd, "started_at": started_at, "score": score,
                    "why": ",".join(sorted(why))})
    # Newest first within a score (two stable sorts): a recent lesson is likelier to still hold.
    out.sort(key=lambda r: r["started_at"] or "", reverse=True)
    out.sort(key=lambda r: -r["score"])
    return out


def cmd_learn_queue(args) -> int:
    dest = resolve_dest(args.dest)
    conn = connect(dest)
    # Not read-only: opening migrates a store older than the lesson tables (it only adds them).
    fconn = load_findings().open_findings(dest)
    resolver = RepoResolver(parse_maps(args.map))
    rows = []
    # Attribution reads every tool call, so it runs only until the limit is filled.
    for row in learn_candidates(conn, fconn, harnesses=args.harness, since=args.since,
                                unlearned=args.unlearned, run_id=args.run_id):
        repos = resolver.session_repos(conn, row.pop("session_id"), row.pop("cwd"))
        ranked = [slug for slug, _ in repos.most_common()]
        row["repo"] = ranked[0] if ranked else "-"
        row["other_repos"] = ranked[1:4]
        if args.repo and row["repo"] not in args.repo:
            continue
        rows.append(row)
        if len(rows) >= args.limit:
            break
    if args.json:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
        return 0
    if not rows:
        print("no candidate sessions")
        return 0
    print(render_table(
        ["harness", "native_id", "started_at", "repo", "score", "why"],
        [[r["harness"], r["native_id"], r["started_at"],
          r["repo"] + (f" (+{len(r['other_repos'])})" if r["other_repos"] else ""),
          r["score"], r["why"]] for r in rows],
    ))
    print(f"\n{len(rows)} candidates; mine them one at a time with `view`, then `record-lessons`")
    return 0


def validate_lessons(payload, conn, session_id: int, harness: str) -> list[dict]:
    if not isinstance(payload, dict) or set(payload) != {"lessons"} \
            or not isinstance(payload["lessons"], list):
        raise Invalid('the payload must be {"lessons": [...]}; an empty list records '
                      "a session that taught nothing durable")
    out, seen = [], set()
    for i, item in enumerate(payload["lessons"]):
        where = f"lessons[{i}]"
        if not isinstance(item, dict) or set(item) != set(LESSON_KEYS):
            raise Invalid(f"{where}: keys must be exactly {', '.join(LESSON_KEYS)}")
        repo, home, label = item["repo"], item["home"], item["label"]
        if not isinstance(repo, str) or not (repo == GLOBAL_REPO or REPO_RE.match(repo)):
            raise Invalid(f"{where}: repo must be owner/name or {GLOBAL_REPO!r}")
        if home not in HOMES:
            raise Invalid(f"{where}: home must be one of {'/'.join(HOMES)}")
        if not isinstance(label, str) or not LABEL_RE.match(label) or len(label) > LABEL_MAX:
            raise Invalid(f"{where}: label must be kebab-case, at most {LABEL_MAX} characters")
        if (repo, label) in seen:
            raise Invalid(f"{where}: {repo} {label} appears twice; merge them into one lesson")
        seen.add((repo, label))
        clean = check_evidence(item, where, conn, session_id, harness)
        clean.update(repo=repo, home=home, label=label,
                     statement=text_field(item, "statement", NOTE_MAX))
        out.append(clean)
    return out


def cmd_record_lessons(args) -> int:
    started = begin_recording(args, LEARN_SKILL, validate_lessons, "lessons")
    if isinstance(started, int):
        return started
    fconn, run_id, harness, native_id, lessons = started
    fconn.execute(
        "DELETE FROM session_lessons WHERE run_id = ? AND harness = ? AND native_id = ?",
        (run_id, harness, native_id),
    )
    fconn.execute(
        "INSERT INTO session_lessons (run_id, harness, native_id, body, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (run_id, harness, native_id, json.dumps(lessons, ensure_ascii=False), now_iso()),
    )
    fconn.commit()
    print(f"recorded {len(lessons)} lesson(s) from {harness}/{native_id} in run {run_id}")
    return 0


def lesson_clusters(conn, fconn) -> list[dict]:
    """Every session's latest lessons grouped by (repo, label), with the newest outcome and
    how many sessions started after it and still showed the lesson (`repeats`)."""
    latest = {(harness, native_id): json.loads(body) for harness, native_id, body in
              fconn.execute("SELECT harness, native_id, body FROM session_lessons WHERE id IN"
                            " (SELECT max(id) FROM session_lessons GROUP BY harness, native_id)")}
    outcomes = {(repo, label): outcome for repo, label, *outcome
                in fconn.execute("SELECT repo, label, status, pr_url, created_at"
                                 " FROM lesson_outcomes ORDER BY id")}
    meta = session_meta(conn, set(latest))
    clusters: dict[tuple[str, str], dict] = {}
    for (harness, native_id), lessons in latest.items():
        _project, seen, _cwd, session_id = meta[(harness, native_id)]
        for lesson in relocated(conn, session_id, harness, lessons):
            key = (lesson["repo"], lesson["label"])
            c = clusters.setdefault(key, {"repo": key[0], "label": key[1], "lessons": []})
            c["lessons"].append({"harness": harness, "native_id": native_id, "seen": seen,
                                 **{k: lesson[k] for k in
                                    ("home", "statement", "ord", "quote", "note")}})
    out = []
    for key, c in clusters.items():
        status, pr_url, since = outcomes.get(key, (None, None, None))
        c.update(sessions=len({(x["harness"], x["native_id"]) for x in c["lessons"]}),
                 homes=dict(Counter(x["home"] for x in c["lessons"])),
                 last_seen=max((x["seen"][:10] for x in c["lessons"] if x["seen"]), default=None),
                 status=status, pr_url=pr_url,
                 repeats=sum((x["seen"] or "") > since for x in c["lessons"])
                 if status in CARRIED_STATUSES else 0)
        out.append(c)
    out.sort(key=lambda c: (c["repo"], -c["sessions"], c["label"]))
    return out


def cmd_lessons(args) -> int:
    dest = resolve_dest(args.dest)
    clusters = [
        c for c in lesson_clusters(connect(dest), load_findings().open_findings(dest))
        if (not args.repo or c["repo"] in args.repo) and (not args.open or c["status"] is None)
        and (not args.repeated or c["repeats"])
    ]
    if args.json:
        for c in clusters:
            print(json.dumps(c, ensure_ascii=False))
        return 0
    if not clusters:
        print("no lessons in this scope")
        return 0
    print(render_table(
        ["repo", "label", "sessions", "last_seen", "homes", "status", "repeats", "statement"],
        [[c["repo"], c["label"], c["sessions"], c["last_seen"],
          ",".join(f"{h}×{n}" if n > 1 else h for h, n in c["homes"].items()),
          c["status"] or "open", c["repeats"], one_line(c["lessons"][-1]["statement"], 80)]
         for c in clusters],
    ))
    for c in clusters:
        if c["pr_url"]:
            print(f"{c['repo']} {c['label']}: {c['pr_url']}")
    return 0


def cmd_lesson_status(args) -> int:
    dest = resolve_dest(args.dest)
    fconn = load_findings().open_findings(dest)
    if not fconn.execute(
        "SELECT 1 FROM session_lessons s, json_each(s.body) j"
        " WHERE json_extract(j.value, '$.repo') = ? AND json_extract(j.value, '$.label') = ?"
        " LIMIT 1", (args.repo, args.label),
    ).fetchone():
        print(f"no recorded lesson {args.repo} {args.label}; `lessons` lists them",
              file=sys.stderr)
        return 2
    fconn.execute(
        "INSERT INTO lesson_outcomes (repo, label, status, pr_url, note, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (args.repo, args.label, args.status, args.pr_url, args.note, now_iso()),
    )
    fconn.commit()
    print(f"{args.repo} {args.label}: {args.status}" + (f" {args.pr_url}" if args.pr_url else ""))
    return 0


# --------------------------------------------------------------------- main


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dest", help="cache root (same resolution as the other transcript skills)")
    sub = ap.add_subparsers(dest="command", required=True)

    q = sub.add_parser("queue", help="candidate sessions worth reviewing")
    q.add_argument("--issue-threshold", type=int, default=5)
    q.add_argument("--sample", type=float, default=0.05,
                   help="fraction of the remaining sessions to sample (default 0.05)")
    q.add_argument("--seed", type=int, default=0, help="sampling seed; same seed, same sample")
    q.add_argument("--limit", type=int, default=200)
    q.add_argument("--harness", action="append", choices=["claude", "pi", "dsh"])
    q.add_argument("--since", help="only sessions started at or after this ISO8601 timestamp")
    q.add_argument("--unreviewed", action="store_true",
                   help="skip sessions that already have review findings")
    q.add_argument("--json", action="store_true", help="JSONL instead of a table")
    q.set_defaults(func=cmd_queue)

    v = sub.add_parser("view", help="one capped session view, for a model to read")
    v.add_argument("session", help="native id or numeric id")
    v.add_argument("--budget", type=int, default=8000, help="max characters (default 8000)")
    v.add_argument("--user-chars", type=int, default=2000,
                   help="max characters of one user turn (default 2000)")
    v.add_argument("--assistant-chars", type=int, default=400)
    v.add_argument("--args-chars", type=int, default=60)
    v.add_argument("--result-chars", type=int, default=160)
    v.set_defaults(func=cmd_view)

    g = sub.add_parser("grep", help="search one whole session, elided messages included")
    g.add_argument("session", help="native id or numeric id")
    g.add_argument("pattern", help="regular expression, case-insensitive")
    g.add_argument("--limit", type=int, default=GREP_LIMIT,
                   help=f"max lines printed (default {GREP_LIMIT})")
    g.add_argument("--context-chars", type=int, default=GREP_CONTEXT,
                   help=f"characters shown around each match (default {GREP_CONTEXT})")
    g.set_defaults(func=cmd_grep)

    r = sub.add_parser("record", help="validate a verdict and store it in findings.db")
    r.add_argument("session", nargs="?", help="native id or numeric id")
    r.add_argument("--run-id", type=int)
    r.add_argument("--new-run", action="store_true", help="start a run; prints its id")
    r.add_argument("--model", help="the model answering the rubric")
    r.add_argument("--agent", help=AGENT_HELP)
    r.add_argument("--file", help="verdict JSON (default: stdin)")
    r.set_defaults(func=cmd_record)

    u = sub.add_parser("rollup", help="count recorded findings")
    u.add_argument("--since")
    u.add_argument("--harness", action="append", choices=["claude", "pi", "dsh"])
    u.add_argument("--by", choices=["category", "tool", "project", "week"], default="category")
    u.add_argument("--min", type=int, default=2)
    u.set_defaults(func=cmd_rollup)

    b = sub.add_parser("rubric", help="print the categories and the verdict shape")
    b.set_defaults(func=cmd_rubric)

    rd = sub.add_parser("read", help="the whole session, paged, tool results hidden")
    rd.add_argument("session", help="native id or numeric id")
    pick = rd.add_mutually_exclusive_group()
    pick.add_argument("--page", type=int, default=1, help="page to print (default 1)")
    pick.add_argument("--index", action="store_true", help="print the page table only")
    pick.add_argument("--around", type=int, metavar="ORD",
                      help="only the messages within --window ords of this one")
    pick.add_argument("--all", action="store_true",
                      help="the whole session at once, long lines wrapped")
    rd.add_argument("--mode", choices=("full", "outline", "auto"), default="full",
                    help="outline: one block per human turn, scripted loops folded; auto: "
                         "outline only when the full render exceeds --budget")
    rd.add_argument("--budget", type=int, default=FULL_BUDGET)
    rd.add_argument("--window", type=int, default=12, help="ords either side, for --around")
    rd.add_argument("--page-chars", type=int, default=PAGE_CHARS,
                    help=f"page size in characters (default {PAGE_CHARS})")
    rd.add_argument("--user-chars", type=int, default=8000)
    rd.add_argument("--assistant-chars", type=int, default=8000)
    rd.add_argument("--args-chars", type=int, default=CALL_CHARS)
    rd.add_argument("--run-id", type=int, help="log this page read for the coverage check")
    rd.add_argument("--out", action="store_true",
                    help="write the page to <cache>/work/run-<run id>/<session>/pages/pN.txt "
                         "instead of printing it")
    rd.set_defaults(func=cmd_read)

    ex = sub.add_parser("expand", help="the full text behind one or more ords, paged")
    ex.add_argument("session", help="native id or numeric id")
    ex.add_argument("ord", type=int, nargs="+")
    ex.add_argument("--offset", type=int, default=0, help="where to start, with one ord")
    ex.add_argument("--chars", type=int, default=EXPAND_CHARS,
                    help=f"characters to print of each ord (default {EXPAND_CHARS})")
    ex.add_argument("--run-id", type=int, help="log this expansion")
    ex.set_defaults(func=cmd_expand)

    ra = sub.add_parser("record-analysis", help="validate a session analysis and store it")
    ra.add_argument("session", nargs="?", help="native id or numeric id")
    ra.add_argument("--run-id", type=int)
    ra.add_argument("--new-run", action="store_true", help="start a run; prints its id")
    ra.add_argument("--model", help="the model writing the analyses")
    ra.add_argument("--agent", help=AGENT_HELP)
    ra.add_argument("--file", help="analysis JSON (default: stdin)")
    ra.set_defaults(func=cmd_record_analysis)

    th = sub.add_parser("themes", help="roll recorded analyses up across sessions")
    th.add_argument("--since")
    th.add_argument("--harness", action="append", choices=["claude", "pi", "dsh"])
    th.add_argument("--run-id", type=int, action="append",
                    help="only analyses recorded in this run; repeat for several")
    th.add_argument("--min", type=int, default=1, help="smallest group shown, in sessions")
    th.set_defaults(func=cmd_themes)

    lb = sub.add_parser("labels", help="recorded went_badly labels by use, to reuse one")
    lb.add_argument("--category", choices=(*CATEGORIES, OTHER))
    lb.add_argument("--limit", type=int, default=100)
    lb.set_defaults(func=cmd_labels)

    sh = sub.add_parser("analysis-shape", help="print the analysis JSON shape")
    sh.set_defaults(func=cmd_analysis_shape)

    an = sub.add_parser("analyzed", help="whether a session already has a recorded analysis")
    an.add_argument("session", nargs="+", help="native id or numeric id; several allowed")
    an.add_argument("--run-id", type=int,
                    help="only an analysis recorded in this run; exit 1 if any session lacks one")
    an.set_defaults(func=cmd_analyzed)

    rn = sub.add_parser("render", help="a recorded analysis as a markdown report")
    rn.add_argument("session", help="native id or numeric id")
    rn.add_argument("--run-id", type=int, help="this run's analysis (default: the latest)")
    rn.set_defaults(func=cmd_render)

    lq = sub.add_parser("learn-queue", help="sessions likely to hold a lesson, with their repo")
    lq.add_argument("--limit", type=int, default=20)
    lq.add_argument("--harness", action="append", choices=["claude", "pi", "dsh"])
    lq.add_argument("--since", help="only sessions started at or after this ISO8601 timestamp")
    lq.add_argument("--repo", action="append", help="only sessions attributed to owner/name")
    lq.add_argument("--unlearned", action="store_true",
                    help="skip sessions already recorded with record-lessons")
    lq.add_argument("--map", action="append", metavar="/FROM=TO",
                    help="rewrite a path prefix before attribution, e.g. a dev container's "
                         "/workspaces to the host directory holding the checkouts")
    lq.add_argument("--run-id", type=int,
                    help="only a transcript-mine run's analyzed sessions, ranked by their "
                         "high and medium issues in a lesson category")
    lq.add_argument("--json", action="store_true", help="JSONL instead of a table")
    lq.set_defaults(func=cmd_learn_queue)

    rl = sub.add_parser("record-lessons", help="validate one session's lessons and store them")
    rl.add_argument("session", nargs="?", help="native id or numeric id")
    rl.add_argument("--run-id", type=int)
    rl.add_argument("--new-run", action="store_true", help="start a run; prints its id")
    rl.add_argument("--model", help="the model mining the lessons")
    rl.add_argument("--agent", help=AGENT_HELP)
    rl.add_argument("--file", help="lessons JSON (default: stdin)")
    rl.set_defaults(func=cmd_record_lessons)

    ls = sub.add_parser("lessons", help="recorded lessons grouped by repo and label")
    ls.add_argument("--repo", action="append", help="only this owner/name (or 'global')")
    ls.add_argument("--open", action="store_true", help="only lessons with no outcome yet")
    ls.add_argument("--repeated", action="store_true",
                    help="only lessons a session showed again after they were applied")
    ls.add_argument("--json", action="store_true", help="JSONL, one lesson group per line")
    ls.set_defaults(func=cmd_lessons)

    st = sub.add_parser("lesson-status", help="record what applying one lesson came to")
    st.add_argument("--repo", required=True)
    st.add_argument("--label", required=True)
    st.add_argument("--status", required=True, choices=LESSON_STATUSES)
    st.add_argument("--pr-url")
    st.add_argument("--note")
    st.set_defaults(func=cmd_lesson_status)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
