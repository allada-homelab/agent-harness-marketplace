#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# ///
"""Run one read-only query against the agent-transcripts index, with capped output.

The caps are the point. The index holds hundreds of megabytes of transcript prose, and a
single message can exceed a megabyte, so an uncapped `SELECT text ...` would empty private
conversations into whatever context is running the query. Every cell is truncated and every
result set is limited unless the caller raises the cap deliberately.
"""

from __future__ import annotations

import argparse
import os
import re
import sqlite3
import sys
from pathlib import Path

DEFAULT_DEST_NAME = "agent-transcripts"

# Dollars per million tokens: input, output, cache read. The one price table of this skill, read
# 2026-12-25 on https://platform.claude.com/docs/en/about-claude/pricing.
PRICES = {
    "fable-5-2": (8, 40, 0.20), "mythos-5-2": (8, 40, 0.20),
    "fable-5-1": (10, 50, 0.25), "mythos-5-1": (10, 50, 0.25),
    "fable-5": (10, 50, 1.00), "mythos-5": (10, 50, 1.00),
    "opus-5-6": (4, 20, 0.20), "opus-5-5": (4, 20, 0.20),
    "opus-5": (5, 25, 0.50), "opus-4-8": (5, 25, 0.50), "opus-4-7": (5, 25, 0.50),
    "opus-4-6": (5, 25, 0.50), "opus-4-5": (5, 25, 0.50),
    "opus-4-1": (15, 75, 1.50), "opus-4": (15, 75, 1.50),
    "sonnet-5-6": (2, 10, 0.10), "sonnet-5-5": (2, 10, 0.10), "sonnet-5": (2, 10, 0.20),
    "sonnet-4-6": (3, 15, 0.30), "sonnet-4-5": (3, 15, 0.30), "sonnet-4": (3, 15, 0.30),
    "haiku-5-5": (0.10, 0.50, 0.01), "haiku-4-5": (1, 5, 0.10),
}
LONG_PROMPT = 100_000  # a call with a longer prompt pays the prices below for all its tokens
LONG_PROMPT_PRICES = {"haiku-5-5": (0.50, 2.50, 0.05)}
# A write to the one-hour cache, which Claude Code uses, as a multiple of the input price.
CACHE_WRITE_RATE = 2
NO_API_CALL = "<synthetic>"  # Claude Code wrote the message itself, so it is free
# The name and version, then only a date, a Bedrock revision or a context size. Any other ending
# may be another model or another price.
MODEL_ID = re.compile(r"(?:^|[./])claude-([a-z]+-\d(?:-\d)?)(?:[-@]\d{8})?(?:-v\d+(?::\d+)?)?(?:\[1m\])?$")


def dollars(model: str | None, input_: int | None, output: int | None, cache_read: int | None,
            cache_write: int | None, prompt: int | None = None) -> float | None:
    """SQL function for the cost recipes: the list price of one API call, NULL when the model has
    no known price. `prompt` is the size of the call's prompt when the tokens are only part of it."""
    if model == NO_API_CALL:
        return 0.0
    match = MODEL_ID.search(model or "")
    name = match[1] if match else None
    if name not in PRICES:
        return None
    input_, output, cache_read, cache_write = (
        n or 0 for n in (input_, output, cache_read, cache_write))
    if prompt is None:
        prompt = input_ + cache_read + cache_write
    prices = LONG_PROMPT_PRICES.get(name) if prompt > LONG_PROMPT else None
    per_input, per_output, per_read = prices or PRICES[name]
    return (input_ * per_input + output * per_output + cache_read * per_read
            + cache_write * per_input * CACHE_WRITE_RATE) / 1e6


def resolve_dest(cli_dest: str | None) -> Path:
    """--dest > $AGENT_TRANSCRIPT_DIR > <user cache dir>/agent-transcripts."""
    if cli_dest:
        return Path(cli_dest).expanduser()
    if os.environ.get("AGENT_TRANSCRIPT_DIR"):
        return Path(os.environ["AGENT_TRANSCRIPT_DIR"]).expanduser()
    cache = os.environ.get("XDG_CACHE_HOME")
    root = Path(cache).expanduser() if cache else Path.home() / ".cache"
    return root / DEFAULT_DEST_NAME


def connect(dest_root: Path) -> sqlite3.Connection:
    """Read-only so a query can never lock or corrupt an index an ingest is writing."""
    db = dest_root / "transcripts.db"
    if not db.exists():
        raise SystemExit(f"no index at {db}; run the transcript-ingest skill first")
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5.0)
    conn.execute("PRAGMA cache_size=-65536")
    conn.execute("PRAGMA temp_store=MEMORY")
    conn.create_function("dollars", -1, dollars, deterministic=True)
    return conn


def render(rows: list, headers: list[str], width: int) -> str:
    """One row per line, every cell truncated to `width` characters."""
    def cell(v):
        s = "" if v is None else str(v)
        s = s.replace("\n", "\\n").replace("\t", " ")
        return s if len(s) <= width else s[:width] + f"…(+{len(s) - width})"

    out = [" | ".join(headers)]
    out += [" | ".join(cell(v) for v in row) for row in rows]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sql", help="a single SELECT statement")
    ap.add_argument("params", nargs="*", help="values for ? placeholders")
    ap.add_argument("--dest")
    ap.add_argument("--limit", type=int, default=50, help="max rows printed (default 50)")
    ap.add_argument("--width", type=int, default=200, help="max chars per cell (default 200)")
    args = ap.parse_args(argv)

    conn = connect(resolve_dest(args.dest))
    cur = conn.execute(args.sql, tuple(args.params))
    rows = cur.fetchmany(args.limit + 1)
    headers = [d[0] for d in cur.description] if cur.description else []
    truncated = len(rows) > args.limit
    print(render(rows[: args.limit], headers, args.width))
    if truncated:
        print(f"… more rows; re-run with a narrower query or a higher --limit", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
