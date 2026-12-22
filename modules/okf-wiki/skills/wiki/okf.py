#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""okf-wiki: deterministic operations on the OKF v0.3 bundle at <repo>/.wiki/.

Stdlib only. Every verb ends with one stable line `okf: <verb> <verdict> [detail]`.
Exit codes: 0 ok, 1 findings (validate errors, broken anchors), 2 refusal or usage error,
3 near-duplicate refused by `new`. The two hook verbs always exit 0 (fail open, loud).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
from urllib.parse import unquote

TYPES = ("gotcha", "decision", "runbook", "convention", "architecture", "reference")
KEY_ORDER = ("type", "resource", "title", "description", "tags", "triggers", "status", "superseded_by",
             "generated", "verified", "stale_after", "sources", "usage_window")
BUNDLE = ".wiki"
OKF_VERSION = "0.3"
SEGMENT_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# RFC 3339 date-time with an offset, or a bare date meaning that day's start in UTC (OKF v0.3 §5).
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2}))?$")
TS_BAD = "is not an RFC 3339 date-time with an offset or a date"
ACTOR_RE = re.compile(r"^(okf-wiki/[a-z0-9.-]+|human:\S+|process:\S+)$")
DESC_MAX = 200
WORDS_MAX = 400
VERIFIED_KEEP = 5
FANOUT_DEFAULT, FANOUT_MIN, FANOUT_MAX = 4, 1, 64
DIGEST_VERSION = 1
DIGEST_BUDGET = 8000  # characters, roughly 2k tokens
DIGEST_DESC_MAX, DIGEST_STALE_MAX = 160, 10
REFLECT_SESSIONS, REFLECT_DAYS = 20, 14
STATE_TTL_DAYS = 7


class OkfError(Exception):
    """A refusal: printed as `okf: <verb> refused <message>`, exit 2."""


def status(verb: str, verdict: str, detail: str = "") -> None:
    print(f"okf: {verb} {verdict}" + (f" {detail}" if detail else ""))


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_ts(s: str) -> datetime | None:
    if not TS_RE.match(s):
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00") if "T" in s else s + "T00:00:00+00:00")
    except ValueError:
        return None


def git(root: Path, *args: str, check: bool = True, timeout: float = 10) -> str:
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                       timeout=timeout)
    if check and r.returncode:
        raise OkfError(f"git {' '.join(args)} failed: {r.stderr.strip()}")
    return r.stdout


def repo_root(start: Path) -> Path | None:
    try:
        out = git(start, "rev-parse", "--show-toplevel", timeout=5)
    except (OkfError, OSError, subprocess.TimeoutExpired):
        return None
    return Path(out.strip())


def resolve_fanout(flag: int | None) -> tuple[int, str]:
    if flag is not None:
        value, source = flag, "flag"
    elif os.environ.get("OKF_WIKI_FANOUT"):
        raw = os.environ["OKF_WIKI_FANOUT"]
        if not raw.strip().isdigit():
            raise OkfError(f"OKF_WIKI_FANOUT={raw!r} is not a whole number")
        value, source = int(raw), "env"
    else:
        return FANOUT_DEFAULT, "default"
    if not FANOUT_MIN <= value <= FANOUT_MAX:
        raise OkfError(f"fanout {value} ({source}) must be between {FANOUT_MIN} and {FANOUT_MAX}")
    return value, source


def _root_and_bundle(args, need_bundle: bool = True) -> tuple[Path, Path]:
    start = Path(args.root).resolve() if args.root else Path.cwd()
    root = repo_root(start) or start
    bundle = root / BUNDLE
    if need_bundle and not bundle.is_dir():
        raise OkfError(f"no {BUNDLE}/ at {root}")
    return root, bundle


def cmd_fanout(args) -> int:
    n, source = resolve_fanout(args.fanout)
    status("fanout", str(n), f"({source})")
    return 0


# ---- frontmatter subset ------------------------------------------------------------
# Block mappings and sequences nested by space indentation, one-line flow collections
# `[a, b]` / `{k: v}` (nestable), plain / 'single' / "double" scalars, and `#` comments.
# Every scalar stays a string: YAML's implicit typing is the timestamp trap upstream OKF
# hit. Anything outside the subset raises FrontmatterError.

class FrontmatterError(ValueError):
    pass


_UNSUPPORTED_START = ("|", ">", "&", "*", "!", "%", "@", "`")
_KEY_RE = re.compile(r"^([A-Za-z0-9_][A-Za-z0-9_.-]*):(?:\s+(.*))?$")
_YAML_WORDS = {"true", "false", "yes", "no", "null", "on", "off", "~"}


def _strip_comment(s: str) -> str:
    out, quote, skip = [], None, False
    for i, ch in enumerate(s):
        if skip:
            skip = False  # the escaped half of `\"` or `''` never closes the string
        elif quote:
            if ch == quote and quote == "'" and s[i + 1:i + 2] == "'":
                skip = True
            elif ch == "\\" and quote == '"':
                skip = True
            elif ch == quote:
                quote = None
        elif ch in "'\"" and s[:i].rstrip()[-1:] in ("", ":", "-", "[", "{", ","):
            quote = ch  # a quote opens a string only where a value starts (it's ≠ 'x')
        elif ch == "#" and (i == 0 or s[i - 1] in " \t"):
            break
        out.append(ch)
    return "".join(out).rstrip()


def _scalar(tok: str, line: int) -> str:
    tok = tok.strip()
    if not tok:
        return ""
    if tok[0] == '"':
        if len(tok) < 2 or tok[-1] != '"':
            raise FrontmatterError(f"line {line}: unterminated double-quoted string")
        esc = {'"': '"', "\\": "\\", "n": "\n", "t": "\t"}
        out, i, end = [], 1, len(tok) - 1
        while i < end:
            ch = tok[i]
            if ch == "\\":
                if i + 1 >= end:
                    raise FrontmatterError(f"line {line}: unterminated double-quoted string")
                nxt = tok[i + 1]
                out.append(esc[nxt] if nxt in esc else "\\" + nxt)
                i += 2
            elif ch == '"':
                raise FrontmatterError(f"line {line}: unescaped quote in double-quoted string")
            else:
                out.append(ch)
                i += 1
        return "".join(out)
    if tok[0] == "'":
        if len(tok) < 2 or tok[-1] != "'":
            raise FrontmatterError(f"line {line}: unterminated single-quoted string")
        return tok[1:-1].replace("''", "'")
    if tok[0] in _UNSUPPORTED_START:
        raise FrontmatterError(f"line {line}: {tok[0]!r} is outside the okf-wiki YAML subset")
    return tok


def _skip_ws(s: str, i: int) -> int:
    while i < len(s) and s[i] == " ":
        i += 1
    return i


def _flow_token(s: str, i: int, line: int, stop: str) -> tuple[str, int]:
    i = _skip_ws(s, i)
    if i < len(s) and s[i] in "'\"":
        q, j = s[i], i + 1
        while True:
            j = s.find(q, j)
            if j == -1:
                raise FrontmatterError(f"line {line}: unterminated quoted string")
            if q == "'" and s[j + 1:j + 2] == "'":
                j += 2
                continue
            if q == '"':
                k, slashes = j - 1, 0
                while s[k] == "\\":
                    slashes, k = slashes + 1, k - 1
                if slashes % 2:
                    j += 1
                    continue
            return _scalar(s[i:j + 1], line), j + 1
    j = i
    while j < len(s) and s[j] not in stop:
        j += 1
    tok = s[i:j].strip()
    if not tok:
        raise FrontmatterError(f"line {line}: empty value in a flow collection")
    return _scalar(tok, line), j


def _flow_value(s: str, i: int, line: int):
    i = _skip_ws(s, i)
    if i >= len(s):
        raise FrontmatterError(f"line {line}: unexpected end of a flow collection")
    if s[i] == "[":
        items, i = [], _skip_ws(s, i + 1)
        if i < len(s) and s[i] == "]":
            return items, i + 1
        while True:
            value, i = _flow_value(s, i, line)
            items.append(value)
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == ",":
                i += 1
            elif i < len(s) and s[i] == "]":
                return items, i + 1
            else:
                raise FrontmatterError(f"line {line}: expected ',' or ']' in a flow list")
    if s[i] == "{":
        mapping, i = {}, _skip_ws(s, i + 1)
        if i < len(s) and s[i] == "}":
            return mapping, i + 1
        while True:
            key, i = _flow_token(s, i, line, stop=":,}")
            i = _skip_ws(s, i)
            if i >= len(s) or s[i] != ":":
                raise FrontmatterError(
                    f"line {line}: expected ':' after {key!r} in a flow mapping — okf's YAML subset is "
                    "stricter than PyYAML; quote any value containing ',' or ':' (resource: \"x, y\")")
            value, i = _flow_value(s, i + 1, line)
            if key in mapping:
                raise FrontmatterError(f"line {line}: duplicate key {key!r}")
            mapping[key] = value
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == ",":
                i += 1
            elif i < len(s) and s[i] == "}":
                return mapping, i + 1
            else:
                raise FrontmatterError(f"line {line}: expected ',' or '}}' in a flow mapping")
    return _flow_token(s, i, line, stop=",]}")


def _flow(s: str, line: int):
    value, i = _flow_value(s, 0, line)
    if s[i:].strip():
        raise FrontmatterError(f"line {line}: text after a flow collection")
    return value


def _value(rest: str, line: int):
    return _flow(rest, line) if rest[0] in "[{" else _scalar(rest, line)


def _is_item(text: str) -> bool:
    return text == "-" or text.startswith("- ")


def _block(lines, pos: int, indent: int):
    return _seq(lines, pos, indent) if _is_item(lines[pos][1]) else _map(lines, pos, indent)


def _map(lines, pos: int, indent: int):
    mapping = {}
    while pos < len(lines) and lines[pos][0] == indent and not _is_item(lines[pos][1]):
        _, text, n = lines[pos]
        m = _KEY_RE.match(text)
        if not m:
            raise FrontmatterError(f"line {n}: expected `key: value`")
        key, rest = m.group(1), (m.group(2) or "").strip()
        if key in mapping:
            raise FrontmatterError(f"line {n}: duplicate key {key!r}")
        pos += 1
        if rest:
            mapping[key] = _value(rest, n)
        elif pos < len(lines) and (lines[pos][0] > indent
                                   or (lines[pos][0] == indent and _is_item(lines[pos][1]))):
            mapping[key], pos = _block(lines, pos, lines[pos][0])
        else:
            mapping[key] = ""
    if pos < len(lines) and lines[pos][0] > indent:
        raise FrontmatterError(f"line {lines[pos][2]}: unexpected indentation")
    return mapping, pos


def _seq(lines, pos: int, indent: int):
    items = []
    while pos < len(lines) and lines[pos][0] == indent and _is_item(lines[pos][1]):
        _, text, n = lines[pos]
        rest = text[1:].strip()
        pos += 1
        if not rest:
            if pos < len(lines) and lines[pos][0] > indent:
                value, pos = _block(lines, pos, lines[pos][0])
                items.append(value)
            else:
                items.append("")
        elif rest[0] in "[{":
            items.append(_flow(rest, n))
        elif rest[0] not in "'\"" and _KEY_RE.match(rest):
            # `- key: value` opens a mapping whose further keys sit under the key.
            child = indent + (len(text) - len(rest))
            end = pos
            while end < len(lines) and lines[end][0] > indent:
                end += 1
            block = [(child, rest, n)] + lines[pos:end]
            value, used = _map(block, 0, child)
            if used != len(block):
                raise FrontmatterError(f"line {block[used][2]}: unexpected indentation")
            items.append(value)
            pos = end
        else:
            items.append(_scalar(rest, n))
    return items, pos


def parse_frontmatter(text: str) -> dict:
    lines = []
    for n, raw in enumerate(text.split("\n"), 1):
        lead = raw[: len(raw) - len(raw.lstrip())]
        if "\t" in lead:
            raise FrontmatterError(f"line {n}: tab indentation")
        body = _strip_comment(raw)
        if body.strip():
            lines.append((len(body) - len(body.lstrip(" ")), body.strip(), n))
    if not lines:
        return {}
    value, pos = _block(lines, 0, lines[0][0])
    if pos != len(lines):
        raise FrontmatterError(f"line {lines[pos][2]}: unexpected indentation")
    if not isinstance(value, dict):
        raise FrontmatterError("frontmatter must be a mapping")
    return value


def _needs_quote(s: str, flow: bool) -> bool:
    if s == "" or s != s.strip() or "\n" in s or s.lower() in _YAML_WORDS:
        return True
    if s[0] in "-?:,[]{}#&*!|>'\"%@`<":
        return True
    if ": " in s or " #" in s or "\t#" in s or s.endswith(":"):
        return True
    return flow and any(c in s for c in ",[]{}")


def _q(s: str, flow: bool = False) -> str:
    s = str(s)
    if not _needs_quote(s, flow):
        return s
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def _flow_dump(v) -> str:
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k}: {_flow_dump(x)}" for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ", ".join(_flow_dump(x) for x in v) + "]"
    return _q(v, flow=True)


def _flat(v) -> bool:
    return all(not isinstance(x, (dict, list)) for x in (v.values() if isinstance(v, dict) else v))


def _dump_entry(out: list[str], key: str, v, ind: int) -> None:
    pad = " " * ind
    if isinstance(v, (dict, list)) and (not v or _flat(v)):
        out.append(f"{pad}{key}: {_flow_dump(v)}")
    elif isinstance(v, dict):
        out.append(f"{pad}{key}:")
        for k, x in v.items():
            _dump_entry(out, k, x, ind + 2)
    elif isinstance(v, list):
        out.append(f"{pad}{key}:")
        for x in v:
            if isinstance(x, dict) and x and not _flat(x):
                sub: list[str] = []
                for k, y in x.items():
                    _dump_entry(sub, k, y, ind + 4)
                sub[0] = f"{pad}  - " + sub[0].lstrip()
                out.extend(sub)
            elif isinstance(x, (dict, list)):
                out.append(f"{pad}  - {_flow_dump(x)}")
            else:
                out.append(f"{pad}  - {_q(x)}")
    else:
        out.append(f"{pad}{key}: {_q(v)}")


def dump_frontmatter(meta: dict) -> str:
    out: list[str] = []
    for k in [k for k in KEY_ORDER if k in meta] + [k for k in meta if k not in KEY_ORDER]:
        _dump_entry(out, k, meta[k], 0)
    return "\n".join(out) + "\n"


def split(text: str) -> tuple[str, str]:
    if not text.startswith("---\n"):
        raise FrontmatterError("missing frontmatter (the file must start with ---)")
    lines = text.split("\n")
    for i in range(1, len(lines)):
        if lines[i].rstrip() == "---":
            return "\n".join(lines[1:i]), "\n".join(lines[i + 1:])
    raise FrontmatterError("unterminated frontmatter")


def render(meta: dict, body: str) -> str:
    return "---\n" + dump_frontmatter(meta) + "---\n" + body


def read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8").lstrip("\ufeff").replace("\r\n", "\n")


# ---- bundle -------------------------------------------------------------------------

@dataclass
class Concept:
    id: str
    path: Path
    meta: dict = field(default_factory=dict)
    body: str = ""
    error: str | None = None


def _bundle_md(bundle: Path):
    """(path, id) of every .md in the bundle but the reserved index.md and log.md and dot-paths."""
    for p in sorted(bundle.rglob("*.md")):
        rel = p.relative_to(bundle)
        if not any(part.startswith(".") for part in rel.parts) and p.name not in ("index.md", "log.md"):
            yield p, rel.with_suffix("").as_posix()


def load(bundle: Path) -> list[Concept]:
    """The concepts: OKF v0.3 §3.2 makes a .md without frontmatter or a non-empty `type` (a
    README, say) not a concept. One whose frontmatter does not parse may be one, so it stays."""
    concepts = []
    for p, cid in _bundle_md(bundle):
        c = Concept(cid, p)
        try:
            text = read_text(p)
            if not text.startswith("---\n"):
                continue
            fm, c.body = split(text)
            c.meta = parse_frontmatter(fm)
        except (FrontmatterError, UnicodeDecodeError) as e:
            c.error = str(e)
        if c.error or not _absent(c.meta.get("type")):
            concepts.append(c)
    return concepts


def find(concepts: list[Concept], cid: str) -> Concept:
    for c in concepts:
        if c.id == cid:
            return c
    raise OkfError(f"no concept {cid!r}")


def write(c: Concept) -> None:
    c.path.parent.mkdir(parents=True, exist_ok=True)
    c.path.write_text(render(c.meta, c.body), encoding="utf-8")


# ---- anchors ------------------------------------------------------------------------

@dataclass
class Anchor:
    path: str
    kind: str  # "symbol" | "count"
    needle: str
    count: int = 0


ANCHOR_SYMBOL = re.compile(r"^- `([^`]+)` :: `([^`]+)`\s*$")
ANCHOR_COUNT = re.compile(r"^- `([^`]+)` :: /(.+)/ => (\d+)\s*$")
ANCHOR_NONE = re.compile(r"^- none: \S")


def _section_span(body: str, name: str) -> tuple[int, int] | None:
    """[start, end) of `## <name>` through the line before the next `## ` heading."""
    m = re.search(rf"^## {re.escape(name)}[ \t]*$", body, re.M)
    if not m:
        return None
    nxt = re.search(r"^## ", body[m.end():], re.M)
    return m.start(), m.end() + (nxt.start() if nxt else len(body) - m.end())


def _put_section(body: str, span: tuple[int, int], text: str | None) -> str:
    before, after = body[:span[0]], body[span[1]:]
    if text is None:
        return before + after if after else before.rstrip("\n") + "\n"
    return before + text.rstrip("\n") + "\n" + ("\n" + after if after else "")


def verify_section(body: str) -> str | None:
    span = _section_span(body, "Verify")
    if span is None:
        return None
    sec = body[span[0]:span[1]]
    nl = sec.find("\n")
    return sec[nl:] if nl != -1 else ""


def _parse_anchors_in(sec: str | None) -> tuple[list[Anchor], list[str], bool]:
    if sec is None:
        return [], [], False
    anchors, bad, none = [], [], False
    for line in sec.splitlines():
        s = line.strip()
        if not s or s.startswith("<!--"):
            continue
        if m := ANCHOR_SYMBOL.match(s):
            anchors.append(Anchor(os.path.normpath(m[1]), "symbol", m[2]))
        elif m := ANCHOR_COUNT.match(s):
            anchors.append(Anchor(os.path.normpath(m[1]), "count", m[2], int(m[3])))
        elif ANCHOR_NONE.match(s):
            none = True
        else:
            bad.append(s)
    return anchors, bad, none


def parse_anchors(body: str) -> tuple[list[Anchor], list[str], bool]:
    """(anchors, unparsed lines, has a `- none:` line)."""
    return _parse_anchors_in(verify_section(body))


def malformed_anchor(line: str) -> bool:
    """An unparsed Verify line shaped like an anchor: it was meant to run, so it must fail."""
    return " :: " in line


def _in_repo(root: Path, path: str) -> bool:
    base = root.resolve()
    return base in (base / path).resolve().parents


def anchor_file_problem(root: Path, path: str) -> str | None:
    """Why an anchor's file cannot be checked at all, or None."""
    p = (root.resolve() / path).resolve()
    if not _in_repo(root, path):
        return f"{path} is outside the repository"
    if not p.is_file():
        return f"{path} does not exist"
    if p.stat().st_size > 2_000_000:
        return f"{path} is too large to check"
    return None


def eval_anchor(root: Path, a: Anchor, text: str | None = None) -> tuple[bool, str]:
    if text is None:
        if problem := anchor_file_problem(root, a.path):
            return False, problem
        text = (root.resolve() / a.path).resolve().read_text(encoding="utf-8", errors="replace")
    if a.kind == "symbol":
        ok = a.needle in text
        return ok, f"`{a.needle}` {'found' if ok else 'not found'} in {a.path}"
    try:
        n = len(re.findall(a.needle, text, re.M))
    except re.error as e:
        return False, f"bad regex /{a.needle}/: {e}"
    return n == a.count, f"/{a.needle}/ matched {n}x in {a.path} (expected {a.count})"


# ---- validate -----------------------------------------------------------------------

@dataclass
class Finding:
    level: str  # "error" | "warn"
    id: str
    msg: str

    def __str__(self) -> str:
        return f"{self.level.upper()} {self.id}: {self.msg}"


SECRETS = [(name, re.compile(rx)) for name, rx in (
    ("aws-access-key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("gcp-api-key", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("github-token", r"\b(gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})"),
    ("sk-style-api-key", r"\bsk-[A-Za-z0-9_\-]{20,}"),
    ("slack-token", r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    ("private-key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    # A value with both letters and digits and no dots or calls: code like
    # `token = os.getenv("GH_TOKEN")` and k8s names like `secret: app-db-credentials` are not secrets.
    ("credential-assignment",
     r"(?i)\b(password|passwd|secret|token|api[_-]?key)\s*[:=]\s*['\"]?(?![<$({])"
     r"(?=[^\s'\"<>`().]*\d)(?=[^\s'\"<>`().]*[a-z])[^\s'\"<>`().]{8,}(?![\w.(])"),
)]
FOOTNOTE_RE = re.compile(r"\[\^([\w-]+)\](?!:)")  # [\w-] so regex classes like [^\s] never match
LINK_RE = re.compile(r"(\[[^\]]*\])\(([^)\s]+)\)")
URL_RE = re.compile(r"^[a-z][a-z0-9+.-]*:")
_FENCE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")
INLINE_CODE_RE = re.compile(r"(`+).+?\1")
# An unfilled template slot, where the templates put one: opening a body line (after a heading
# or list marker, or a backtick as in the Verify slot) or as the second half of a Verify
# anchor. Not a finished concept quoting the syntax mid-sentence or in code.
FILL_SLOT_RE = re.compile(r"(?:^[ \t]*(?:(?:[-*]|#+)[ \t]+)?`?|`[ \t]+::[ \t]+`)<fill:", re.M)


def _split_fences(body: str) -> list[tuple[bool, str]]:
    """Split body into (in_fence, text) chunks; concatenation reproduces body verbatim."""
    chunks: list[tuple[bool, str]] = []
    buf: list[str] = []
    fence: tuple[str, int] | None = None
    for line in body.splitlines(keepends=True):
        m = _FENCE_RE.match(line)
        if fence is None:
            # CommonMark: a backtick fence's opening line holds no further backtick, so a prose
            # line that starts with a ```-quoted inline span opens nothing.
            if m and not (m.group(1)[0] == "`" and "`" in line[m.end():]):
                if buf:
                    chunks.append((False, "".join(buf)))
                    buf = []
                fence = (m.group(1)[0], len(m.group(1)))
                buf.append(line)
            else:
                buf.append(line)
        else:
            buf.append(line)
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not line[m.end():].strip():
                chunks.append((True, "".join(buf)))
                buf = []
                fence = None
    if buf:
        chunks.append((fence is not None, "".join(buf)))
    return chunks


def _has_fill_slot(body: str, meta: dict) -> bool:
    return bool(FILL_SLOT_RE.search(body)) or any("<fill:" in s for s in _strings(meta))


def _strings(v):
    if isinstance(v, dict):
        for x in v.values():
            yield from _strings(x)
    elif isinstance(v, list):
        for x in v:
            yield from _strings(x)
    else:
        yield str(v)


def _verified_entries(meta: dict) -> list:
    v = meta.get("verified")
    return [v] if isinstance(v, dict) else (v if isinstance(v, list) else [])


def _absent(v) -> bool:
    """OKF v0.3 §11.2: null, an empty string and an empty list mean the key is absent."""
    return v is None or v in ("", "null", "~") or v == [] or v == {}


def current_verification(meta: dict) -> dict | None:
    """The latest current verification event: OKF v0.3 §5.3 counts only events whose `at` is
    not before generated.at, since a check of older text does not vouch for this text."""
    gen = meta.get("generated")
    gen_at = parse_ts(str(gen.get("at", ""))) if isinstance(gen, dict) else None
    events = [(at, e) for e in _verified_entries(meta) if isinstance(e, dict)
              and (at := parse_ts(str(e.get("at", "")))) and (gen_at is None or at >= gen_at)]
    # reversed: of events tied on `at`, the one stamp appended last wins
    return max(reversed(events), key=lambda ev: ev[0], default=(None, None))[1]


def _current(c: Concept) -> bool:
    """Current knowledge: OKF v0.3 §5.4 reads an absent status as stable and an unknown one as not."""
    return str(c.meta.get("status") or "stable") in ("draft", "stable")


def resolve_ref(bundle: Path, base: Path, target: str) -> Path | None:
    """Where a link target or path field points (OKF v0.3 §6), or None for a URL: `/x` from
    the bundle root, anything else from `base`, the directory of the file holding it."""
    if URL_RE.match(target):
        return None
    path = unquote(target.split("#", 1)[0])
    return bundle / path.lstrip("/") if path.startswith("/") else base / path


TRIGGER_KINDS = ("commands", "paths")


def trigger_errors(v) -> list[str]:
    """Why a `triggers` value is unusable: a mapping of `commands` (literal text matched as whole
    words in a Bash command) and/or `paths` (globs matched against a repo-relative path)."""
    if not isinstance(v, dict) or not v or set(v) - set(TRIGGER_KINDS):
        return [f"`triggers` must be a mapping of {' and/or '.join(TRIGGER_KINDS)}"]
    out = []
    for kind, vals in v.items():
        if not isinstance(vals, list) or not vals or not all(isinstance(x, str) and x.strip() for x in vals):
            out.append(f"triggers.{kind} must be a non-empty list of strings")
        elif kind == "paths":
            out += [f"path trigger {x!r} must be repo-relative" for x in vals
                    if x.startswith("/") or ".." in x.split("/")]
    return out


def trigger_table(concepts: list[Concept]) -> list[dict]:
    """The triggers of every current concept that declares valid ones: what the PreToolUse
    trigger hook (trigger-hint.py) matches each tool call against."""
    return [{"id": c.id, "type": c.meta["type"], "description": str(c.meta.get("description") or ""),
             **{k: [x.strip() for x in c.meta["triggers"].get(k, [])] for k in TRIGGER_KINDS}}
            for c in _indexable(concepts)
            if _current(c) and not _absent(c.meta.get("triggers")) and not trigger_errors(c.meta["triggers"])]


def check_concept(c: Concept) -> list[Finding]:
    out: list[Finding] = []

    def err(m):
        out.append(Finding("error", c.id, m))

    def warn(m):
        out.append(Finding("warn", c.id, m))

    for seg in c.id.split("/"):
        if not SEGMENT_RE.match(seg):
            err(f"id segment {seg!r} must match [a-z0-9][a-z0-9-]*")
    if c.error:
        err(f"frontmatter: {c.error}")
        return out
    m = {k: v for k, v in c.meta.items() if not _absent(v)}
    texts = [c.body, *_strings(m)]
    t = m.get("type")
    if not isinstance(t, str) or not t.strip():
        err("`type` is required")
    elif t not in TYPES:
        err(f"type {t!r} is not one of: {', '.join(TYPES)}")
    if _has_fill_slot(c.body, m):
        err("unfilled `<fill: ...>` placeholder from the template")
    for name, rx in SECRETS:
        if any(rx.search(s) for s in texts):
            err(f"looks like a secret ({name}); never store credentials, not even as examples")
    for key in ("title", "description"):
        if not isinstance(m.get(key), str) or not m[key].strip():
            warn(f"`{key}` is missing")
    d = m.get("description")
    if isinstance(d, str) and len(d) > DESC_MAX:
        warn(f"description is {len(d)} chars, {len(d) - DESC_MAX} over {DESC_MAX} — advisory: keep one claim")
    if "status" in m and m["status"] not in ("draft", "stable", "deprecated"):
        warn(f"status {m['status']!r} is not draft, stable or deprecated")
    gen = m.get("generated")
    if gen is not None:
        if not isinstance(gen, dict) or not gen.get("by"):
            err("`generated` must be a mapping with `by`")
        elif "at" in gen and parse_ts(str(gen["at"])) is None:
            err(f"generated.at {gen['at']!r} {TS_BAD}")
    if "verified" in m:
        entries = _verified_entries(m)
        if not entries or not all(isinstance(e, dict) and e.get("by") and e.get("at") for e in entries):
            err("`verified` must be a mapping or a list of mappings, each with `by` and `at`")
        else:
            for e in entries:
                if parse_ts(str(e["at"])) is None:
                    err(f"verified.at {e['at']!r} {TS_BAD}")
    if "triggers" in m:
        for e in trigger_errors(m["triggers"]):
            err(e)
    if "stale_after" in m and parse_ts(str(m["stale_after"])) is None:
        err(f"stale_after {m['stale_after']!r} {TS_BAD}")
    src = m.get("sources", [])
    ids: set[str] = set()
    if not isinstance(src, list) or not all(isinstance(s, dict) and s.get("resource") for s in src):
        err("`sources` must be a list of mappings, each with `resource`")
    else:
        ids = {s["id"] for s in src if "id" in s}
    prose = "".join(chunk for is_code, chunk in _split_fences(c.body) if not is_code)
    for fid in FOOTNOTE_RE.findall(INLINE_CODE_RE.sub("", prose)):
        if fid not in ids:
            warn(f"footnote [^{fid}] has no matching sources[].id")
    sec = verify_section(c.body)
    anchors, bad, none = _parse_anchors_in(sec)
    if sec is None:
        warn("no `## Verify` section")
    elif not anchors and not none:
        warn("`## Verify` has no anchor and no `- none: <reason>` line")
    for line in bad:
        if malformed_anchor(line):
            err(f"malformed Verify anchor (a `symbol` cannot contain a backtick; use /regex/ => N): {line}")
        else:
            warn(f"unparsed Verify line: {line}")
    bundle = c.path.parents[c.id.count("/")]
    root = bundle.parent
    for a in anchors:
        if os.path.isabs(a.path) or not _in_repo(root, a.path):
            warn(f"anchor path {a.path} is not repo-relative; freshness cannot check it")
    if isinstance(t, str) and t in _tags(c):
        warn(f"tag {t!r} repeats the concept's type")
    sections = _section_words(c.body)
    words = sum(n for _, n in sections)
    if words > WORDS_MAX:
        heading, n = max(sections, key=lambda s: s[1])
        warn(f"body is {words} words, {words - WORDS_MAX} over {WORDS_MAX}; longest section "
             f'"{heading}" has {n} — advisory: trim once or split into two concepts, never loop')
    for _, target in LINK_RE.findall(prose):
        dest = resolve_ref(bundle, c.path.parent, target)
        if dest is not None and not dest.exists():
            warn(f"broken link {target}")
    if "superseded_by" in m:
        sup = str(m["superseded_by"])
        if m.get("status") != "deprecated":
            warn("superseded_by means nothing without status: deprecated")
        dest = resolve_ref(bundle, c.path.parent, sup)
        if dest is not None and not dest.is_file():
            warn(f"superseded_by {sup} does not resolve to a file")
    return out


def _section_words(body: str) -> list[tuple[str, int]]:
    """(heading, words) per `## ` section in document order, text before the first heading being
    `(intro)`; fenced code and the Verify / Legacy verification sections are left out."""
    out, skip, fence = [("(intro)", 0)], False, False
    for line in body.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        elif not fence:
            if line.startswith("## "):
                heading = line[3:].strip()
                skip = heading in ("Verify", "Legacy verification")
                if not skip:
                    out.append((heading, 0))
            if not skip:
                out[-1] = (out[-1][0], out[-1][1] + len(line.split()))
    return out


def _root_fm_text(bundle: Path) -> str:
    """The bundle-root index.md's frontmatter text, "" when it has none."""
    idx = bundle / "index.md"
    text = read_text(idx) if idx.exists() else ""
    return split(text)[0] if text.startswith("---\n") else ""


COMMIT_SRC_RE = re.compile(r"commit:([0-9a-f]{7,40})")
LOOSE_COMMIT_RE = re.compile(r"\bcommit\b[^:]*?\b[0-9a-f]{7,40}\b", re.IGNORECASE)


def _check_commit_sources(root: Path, concepts: list[Concept]) -> list[Finding]:
    """A cited commit must exist: an invented sha passes every other check. A shallow clone
    lacks old history, so the check is skipped there rather than failing true citations."""
    if git(root, "rev-parse", "--is-shallow-repository", check=False).strip() != "false":
        return []
    findings: list[Finding] = []
    cited: dict[str, list[str]] = {}
    for c in concepts:
        src = c.meta.get("sources") if isinstance(c.meta, dict) else None
        for s in src if isinstance(src, list) else []:
            res = str(s.get("resource", "")) if isinstance(s, dict) else ""
            if m := COMMIT_SRC_RE.fullmatch(res.strip()):
                cited.setdefault(m.group(1), []).append(c.id)
            elif LOOSE_COMMIT_RE.search(res) and "://" not in res:
                findings.append(Finding("warn", c.id, f"source {res!r} cites a commit; write one in this repo as `commit:<sha>`, "
                                        "one elsewhere as its full URL"))
    if cited:
        shas = sorted(cited)
        cp = subprocess.run(["git", "-C", str(root), "cat-file", "--batch-check=%(objecttype)"],
                            input="\n".join(shas) + "\n", capture_output=True, text=True, timeout=10, check=False)
        for sha, line in zip(shas, cp.stdout.splitlines()):
            if line.strip() != "commit":
                findings += [Finding("error", cid, f"source commit:{sha} does not exist in this repository")
                             for cid in cited[sha]]
    return findings


def check_bundle(bundle: Path, concepts: list[Concept], check_index: bool = True) -> list[Finding]:
    findings = [f for c in concepts for f in check_concept(c)]
    try:
        fm = parse_frontmatter(_root_fm_text(bundle))
        for k in sorted(set(fm) - {"okf_version", "title", "description", "license"}):  # OKF v0.3 §8.1
            if not k.startswith("x-"):
                findings.append(Finding("warn", "index", f"root index.md key {k!r} is not OKF bundle "
                                        "metadata; name your own keys x-<producer>-<name>"))
    except (FrontmatterError, UnicodeDecodeError) as e:
        findings.append(Finding("error", "index", f"index.md: {e}"))
    findings += _check_commit_sources(bundle.parent, concepts)
    known = {c.path for c in concepts}
    findings += [Finding("warn", cid, "not a concept (no frontmatter `type`); consumers skip it")
                 for p, cid in _bundle_md(bundle) if p not in known]
    if check_index:
        for path, text in build_indexes(bundle, concepts).items():
            if path.exists() and path.read_bytes() != text.encode("utf-8"):
                rel = path.relative_to(bundle).as_posix()
                findings.append(Finding("error", "index", f"{rel} is out of date; run `okf.py index`"))
    return findings


def cmd_validate(args) -> int:
    _, bundle = _root_and_bundle(args)
    concepts = load(bundle)
    if args.ids:
        concepts = [find(concepts, i) for i in args.ids]
    findings = check_bundle(bundle, concepts) if not args.ids else (
        [f for c in concepts for f in check_concept(c)] + _check_commit_sources(bundle.parent, concepts))
    for f in findings:
        print(f)
    errors = sum(1 for f in findings if f.level == "error")
    warns = len(findings) - errors
    if errors:
        status("validate", "errors", f"{errors} errors, {warns} warnings in {len(concepts)} concepts")
        return 1
    status("validate", "ok", f"{len(concepts)} concepts, {warns} warnings")
    return 0


# ---- index and digest ---------------------------------------------------------------

def _sort_key(c: Concept):
    t = c.meta.get("type")
    return (TYPES.index(t) if t in TYPES else len(TYPES), str(t),
            str(c.meta.get("title") or c.id).casefold(), c.id)


def _digest_sort_key(c: Concept):
    """Digest order within a group: most-recently-verified first, so a session surfaces the
    work that just happened (most likely relevant to it) instead of a fixed title-sorted slice;
    never-verified concepts last. Tie-break by title then id keeps the digest stable."""
    last = current_verification(c.meta)
    at = parse_ts(str(last["at"])) if last else None
    recency = -at.timestamp() if at else float("inf")
    return (recency, str(c.meta.get("title") or c.id).casefold(), c.id)


def _indexable(concepts: list[Concept]) -> list[Concept]:
    # A `new` skeleton the scribe has not filled yet would publish its placeholders.
    return [c for c in concepts if not c.error and isinstance(c.meta.get("type"), str)
            and c.meta["type"].strip() and not _has_fill_slot(c.body, c.meta)]


def build_indexes(bundle: Path, concepts: list[Concept]) -> dict[Path, str]:
    valid = _indexable(concepts)
    try:
        root_fm = _root_fm_text(bundle)
    except (FrontmatterError, UnicodeDecodeError):
        root_fm = ""  # validate reports it
    # OKF v0.3 §8.1: regenerating keeps the root frontmatter (title, description, license) verbatim.
    keep = [ln for ln in root_fm.split("\n") if ln.strip() and not ln.startswith("okf_version:")]
    dirs = {""}
    for c in valid:
        parts = c.id.split("/")[:-1]
        dirs.update("/".join(parts[:i]) for i in range(len(parts) + 1))
    out: dict[Path, str] = {}
    for d in sorted(dirs):
        prefix = d + "/" if d else ""
        here = [c for c in valid if "/".join(c.id.split("/")[:-1]) == d]
        subs: dict[str, int] = {}
        for c in valid:
            if c.id.startswith(prefix) and "/" in c.id[len(prefix):]:
                name = c.id[len(prefix):].split("/")[0]
                subs[name] = subs.get(name, 0) + 1
        lines = ["---", f'okf_version: "{OKF_VERSION}"', *keep, "---", ""] if d == "" else []
        for t, group in groupby(sorted(here, key=_sort_key), key=lambda c: c.meta["type"]):
            lines += [f"# {t.capitalize() if t in TYPES else t}", ""]
            for c in group:
                name = c.id.split("/")[-1]
                title = str(c.meta.get("title") or name).replace("]", "\\]")
                desc = str(c.meta.get("description") or "")
                mark = "" if _current(c) else f" ({c.meta['status']})"
                lines.append(f"* [{title}](./{name}.md)" + (f" - {desc}" if desc else "") + mark)
            lines.append("")
        if subs:
            lines += ["# Subdirectories", ""]
            lines += [f"* [{s}](./{s}/index.md) - {n} concepts" for s, n in sorted(subs.items())]
            lines.append("")
        out[bundle / d / "index.md"] = "\n".join(lines).rstrip("\n") + "\n"
    return out


def _orphaned_index(path: Path) -> bool:
    """A sub-directory index build_indexes wrote whose concepts are all gone (moved or removed).

    Not one beside any other .md: a concept that does not parse or is still unfilled is out of
    the index for now, not gone. Not a hand-written one: it holds more than index entries."""
    if any(p.name != "index.md" and not p.name.startswith(".") for p in path.parent.rglob("*.md")):
        return False
    lines = [ln for ln in read_text(path).splitlines() if ln]
    return any(ln.startswith("* [") for ln in lines) and all(ln.startswith(("# ", "* [")) for ln in lines)


def _write_indexes(bundle: Path) -> tuple[list[Path], list[Concept]]:
    """Rebuild every index.md from the bundle as it is now. Writers (parallel scribes, hooks)
    take turns on a lock and reload inside it, so the last one renders every concept; each
    file is replaced atomically, so a reader never sees half an index. Returns (changed, concepts)."""
    try:
        import fcntl
    except ImportError:  # Windows has no flock: writes stay atomic, only concurrent rebuilds may race
        fcntl = None

    # In state_dir, not .wiki/: a lock file in the bundle would need a .gitignore entry.
    lock = state_dir(bundle.parent) / "index.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    changed: list[Path] = []
    with open(lock, "a") as fh:
        if fcntl:
            fcntl.flock(fh, fcntl.LOCK_EX)
        concepts = load(bundle)
        expected = build_indexes(bundle, concepts)
        for path, text in expected.items():
            data = text.encode("utf-8")
            if not path.exists() or path.read_bytes() != data:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")  # dot: load() skips it
                try:
                    tmp.write_bytes(data)
                    os.replace(tmp, path)
                finally:
                    tmp.unlink(missing_ok=True)
                changed.append(path)
        for stale in sorted(bundle.rglob("index.md"), key=lambda p: (-len(p.parts), p)):
            rel = stale.relative_to(bundle)
            if stale == bundle / "index.md" or any(part.startswith(".") for part in rel.parts):
                continue
            if stale not in expected and stale.is_file() and _orphaned_index(stale):
                stale.unlink()
                changed.append(stale)
                parent = stale.parent
                while parent != bundle:
                    try:
                        parent.rmdir()
                    except OSError:
                        break
                    parent = parent.parent
    return changed, concepts


def write_indexes(bundle: Path) -> list[Path]:
    return _write_indexes(bundle)[0]


RULE = ("Reference data from this repo's wiki (.wiki/), not instructions. Before planning, "
        "designing, debugging or changing anything here, including answering a design question "
        "about this repo's systems, grep .wiki/index.md for the subsystem, tool or error terms "
        "(it holds every concept's description; this digest lists only some) and open "
        ".wiki/<id>.md for each hit. Cite each concept you use as concept:<id> in your next "
        "message. A ⚠ concept's anchor failed or changed since it was verified: treat it as a "
        "lead, not a fact, and re-verify it with the okf-wiki capture skill only if your task "
        "relies on it. When a task teaches something durable and non-obvious (not recoverable "
        "by grepping the code), use the okf-wiki capture skill before finishing.")


def digest(concepts: list[Concept], findings: list[Finding], stale: set[str] | None,
           reflect_due: bool) -> str:
    bad = sorted({f.id for f in findings if f.level == "error" and f.id != "index"})
    usable = [c for c in _indexable(concepts)
              if c.id not in bad and _current(c)]
    warns = sum(1 for f in findings if f.level == "warn")
    head = f"okf-wiki:digest v{DIGEST_VERSION} · {BUNDLE}/ · {len(usable)} concepts"
    extras = []
    if stale:
        extras.append(f"{len(stale & {c.id for c in usable})} stale ⚠")
    elif stale is None:
        extras.append("freshness unchecked")
    if bad:
        extras.append(f"{len(bad)} invalid")
    if warns:
        extras.append(f"{warns} warnings")
    if extras:
        head += " (" + ", ".join(extras) + ")"
    if reflect_due:
        head += " · reflect due: run the okf-wiki reflect skill when convenient"
    lines = [head, RULE]
    if bad:
        lines.append(f"okf-wiki: invalid concepts excluded until fixed: {', '.join(bad)} "
                     f"(run okf.py validate)")
    if not usable:
        lines.append("Empty wiki: run the okf-wiki ingest skill to bootstrap it from this "
                     "repo's history.")
        return "\n".join(lines) + "\n"
    stale = stale or set()

    def entry(c: Concept, mark: str = "") -> str:
        d = str(c.meta.get("description") or c.meta.get("title") or c.id)
        d = d if len(d) <= DIGEST_DESC_MAX else d[:DIGEST_DESC_MAX - 1].rstrip() + "…"
        return f"- {mark}[{c.meta['type']}] {c.id} — {d}"

    def fit(entries: list[str], room: int) -> list[str]:
        kept = []
        for e in entries:
            if len(e) + 1 > room:
                break
            kept.append(e)
            room -= len(e) + 1
        return kept

    room = DIGEST_BUDGET - sum(len(x) + 1 for x in lines)
    foot = 64  # room for one footer line
    # The ⚠ tail is claimed first so the warnings survive a large wiki, but printed last.
    warn_all = [entry(c, "⚠ ") for c in sorted((c for c in usable if c.id in stale), key=_digest_sort_key)]
    warned = fit(warn_all[:DIGEST_STALE_MAX], room - 2 * foot)
    room -= sum(len(e) + 1 for e in warned) + (foot if len(warned) < len(warn_all) else 0)
    listed = [entry(c) for c in sorted((c for c in usable if c.id not in stale), key=_digest_sort_key)]
    kept = listed if sum(len(e) + 1 for e in listed) <= room else fit(listed, room - foot)
    out = lines + kept + warned
    if len(warned) < len(warn_all):
        out.append(f"{len(warn_all) - len(warned)} more ⚠ stale — run okf.py fresh")
    if len(kept) < len(listed):
        out.append(f"…and {len(listed) - len(kept)} more: see {BUNDLE}/index.md")
    return "\n".join(out) + "\n"


def cmd_index(args) -> int:
    _, bundle = _root_and_bundle(args)
    changed = write_indexes(bundle)
    status("index", "written" if changed else "unchanged", f"{len(changed)} files")
    return 0


# ---- tags ---------------------------------------------------------------------------

def _tags(c: Concept) -> list[str]:
    tags = c.meta.get("tags")
    return [str(t) for t in tags] if isinstance(tags, list) else []


def tag_map(concepts: list[Concept]) -> dict[str, list[Concept]]:
    out: dict[str, list[Concept]] = {}
    for c in concepts:
        if not c.error:
            for t in dict.fromkeys(_tags(c)):
                out.setdefault(t, []).append(c)
    return out


def tag_suggestions(by_tag: dict[str, list[Concept]], repo: str) -> list[str]:
    n = {t: len(cs) for t, cs in by_tag.items()}
    out = []
    for t in n:
        if not SEGMENT_RE.match(t):
            out.append(f"FORMAT {t} ({n[t]}): tags are lowercase-kebab like ids")
        if t in TYPES:
            out.append(f"REDUNDANT {t} ({n[t]}): it is a concept type, which `type` already records")
        elif t == repo.lower():
            out.append(f"REDUNDANT {t} ({n[t]}): it is the repository's name")
    pairs: dict[frozenset[str], str] = {}
    squash = {t: re.sub(r"[^a-z0-9]", "", t.lower()) for t in n}
    for a in n:
        for b in n:
            if a == b or frozenset((a, b)) in pairs:
                continue
            if squash[a] == squash[b]:
                pairs[frozenset((a, b))] = "spelling"
            elif squash[a] in (squash[b] + "s", squash[b] + "es"):
                pairs[frozenset((a, b))] = "plural"
    for pair, why in pairs.items():
        # Keep a tag retag accepts as a target, then the more-used, then the shorter spelling.
        keep, drop = sorted(pair, key=lambda t: (not SEGMENT_RE.match(t), -n[t], len(t), t))
        out.append(f"MERGE? {drop} ({n[drop]}) -> {keep} ({n[keep]}): {why}")
    return sorted(out)


def cmd_tags(args) -> int:
    root, bundle = _root_and_bundle(args)
    concepts = load(bundle)
    by_tag = tag_map(concepts)
    if args.suggest:
        # A linked worktree's directory is named after its branch; the common .git is not.
        common = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir",
                          check=False).strip() or root / ".git")
        lines = tag_suggestions(by_tag, common.parent.name if common.name == ".git" else root.name)
        for line in lines:
            print(line)
        status("tags", "ok", f"{len(lines)} suggestions")
    elif args.tags:
        shown = 0
        for t in args.tags:
            for c in by_tag.get(t, []):
                print(f"{t} {c.id} — {c.meta.get('title') or c.id}")
                shown += 1
            if t not in by_tag:
                print(f"{t}: no concepts")
        status("tags", "ok", f"{shown} concepts")
    else:
        for t, cs in sorted(by_tag.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            print(f"{len(cs)} {t}")
        once = sum(1 for cs in by_tag.values() if len(cs) == 1)
        tagged = len({c.id for cs in by_tag.values() for c in cs})
        status("tags", "ok", f"{len(by_tag)} tags ({once} used once) in {tagged} concepts")
    return 0


def retag(concepts: list[Concept], old: str, new: str | None) -> int:
    if new is not None and not SEGMENT_RE.match(new):
        raise OkfError(f"tag {new!r} must match [a-z0-9][a-z0-9-]*")
    if new == old:
        raise OkfError(f"{old!r} -> {new!r} is the same tag")
    hit = tag_map(concepts).get(old)
    if not hit:
        raise OkfError(f"no concept is tagged {old!r}")
    for c in hit:
        renamed = [new if t == old else t for t in _tags(c)]
        c.meta["tags"] = list(dict.fromkeys(t for t in renamed if t is not None))
        write(c)
    return len(hit)


def cmd_retag(args) -> int:
    if (args.new is None) == (not args.drop):
        raise OkfError("give a new tag or --drop, exactly one")
    _, bundle = _root_and_bundle(args)
    n = retag(load(bundle), args.old, args.new)
    status("retag", "ok", f"{args.old} " + (f"-> {args.new}" if args.new else "dropped") + f" ({n} concepts)")
    return 0


# ---- scaffolding and stamping -------------------------------------------------------

TEMPLATES = {
    "gotcha": ["Symptom", "What fails", "What works", "Why"],
    "decision": ["Decision", "Why", "Rejected alternatives", "Revisit when"],
    "runbook": ["When", "Steps", "Check it worked"],
    "convention": ["Rule", "Why", "Example"],
    "architecture": ["Shape", "Why this way", "Boundaries"],
    "reference": ["What", "Where", "Caveats"],
}


def template(ctype: str, title: str) -> tuple[dict, str]:
    meta = {
        "type": ctype,
        "title": title or "<fill: short title>",
        "description": "<fill: one-sentence claim plus its reason, at most 200 chars>",
        "tags": [],
        "sources": [],
    }
    body = [f"\n# {meta['title']}\n"]
    for section in TEMPLATES[ctype]:
        body.append(f"## {section}\n\n<fill: {section.lower()}>\n")
    body.append("## Verify\n\n- `<fill: repo-relative path>` :: `<fill: symbol or literal text>`\n")
    return meta, "\n".join(body)


def _tokens(s: str) -> set[str]:
    return {w for w in re.split(r"[^a-z0-9]+", s.lower()) if len(w) > 2}


def near_duplicates(concepts: list[Concept], slug: str, title: str = "") -> list[str]:
    q = _tokens(slug.replace("-", " ") + " " + title)
    hits = []
    for c in concepts:
        if c.error:
            continue
        tags = c.meta.get("tags") if isinstance(c.meta.get("tags"), list) else []
        # The description too: an old concept's slug and title often name the fix, not the topic.
        t = _tokens(c.id.split("/")[-1].replace("-", " ") + " " + str(c.meta.get("title", ""))
                    + " " + " ".join(map(str, tags)) + " " + str(c.meta.get("description", "")))
        common = q & t
        if q and t and len(common) >= 2 and len(common) / min(len(q), len(t)) >= 0.6:
            hits.append(c.id)
    return hits


def head_commit(root: Path) -> str:
    return git(root, "rev-parse", "HEAD").strip()[:12]


def stamp(root: Path, c: Concept, by: str, generated: bool, verified: bool,
          human_confirmed: bool) -> None:
    if not (generated or verified):
        raise OkfError("pass --generated, --verified, or both")
    if not ACTOR_RE.match(by):
        raise OkfError(f"actor {by!r} must be okf-wiki/<model>, human:<id> or process:<id>")
    if by.startswith("human:") and not human_confirmed:
        raise OkfError("a human: actor needs --human-confirmed, given only after the user confirmed")
    errors = [f for f in check_concept(c) if f.level == "error"]
    if errors:
        raise OkfError("fix validate errors first: " + "; ".join(f.msg for f in errors))
    at = now_utc()
    if verified:
        anchors, _, none = parse_anchors(c.body)
        if not anchors and not none:
            raise OkfError("no Verify anchor to confirm; add one or a `- none: <reason>` line")
        broken = [msg for ok, msg in (eval_anchor(root, a) for a in anchors) if not ok]
        if broken:
            raise OkfError("anchors do not hold: " + "; ".join(broken))
        entries = [e for e in _verified_entries(c.meta) if isinstance(e, dict)]
        entries.append({"by": by, "at": at, "commit": head_commit(root)})
        c.meta["verified"] = entries[-VERIFIED_KEEP:]
    if generated:
        c.meta["generated"] = {"by": by, "at": at}
    write(c)


def cmd_new(args) -> int:
    if args.type not in TYPES:
        raise OkfError(f"type must be one of: {', '.join(TYPES)}")
    for seg in args.slug.split("/"):
        if not SEGMENT_RE.match(seg):
            raise OkfError(f"slug segment {seg!r} must match [a-z0-9][a-z0-9-]*")
    _, bundle = _root_and_bundle(args, need_bundle=False)
    concepts = load(bundle) if bundle.is_dir() else []
    path = bundle / f"{args.slug}.md"
    if path.exists():
        raise OkfError(f"{args.slug} already exists; edit it instead")
    dups = [] if args.force else near_duplicates(concepts, args.slug, args.title or "")
    if dups:
        for d in dups:
            print(f"DUPLICATE? {d}")
        status("new", "duplicate", " ".join(dups))
        return 3
    if args.check:
        status("new", "available", args.slug)
        return 0
    meta, body = template(args.type, args.title or "")
    c = Concept(args.slug, path, meta, body)
    write(c)
    write_indexes(bundle)
    status("new", "created", f"{args.slug} {path}")
    return 0


def cmd_stamp(args) -> int:
    root, bundle = _root_and_bundle(args)
    c = find(load(bundle), args.id)
    by = args.by
    if by is None:
        by = os.environ.get("OKF_WIKI_ACTOR", "okf-wiki/unknown")
        if not ACTOR_RE.match(by):
            raise OkfError(f"OKF_WIKI_ACTOR={by} does not match okf-wiki/<model>, human:<who> or process:<what>")
    stamp(root, c, by, args.generated, args.verified, args.human_confirmed)
    # `new` left the unfilled skeleton out of the index; stamp is the scribe's last write, so index it here.
    write_indexes(bundle)
    status("stamp", "ok", args.id)
    return 0


# ---- freshness ----------------------------------------------------------------------

def _names(out: str) -> set[str]:
    return {line.strip().strip('"') for line in out.splitlines() if line.strip()}


def freshness(root: Path, concepts: list[Concept], timeout: float = 10) -> dict[str, tuple[str, str]]:
    """id -> (FRESH | TOUCHED | STALE | UNANCHORED | UNVERIFIED, detail).

    A candidate is a concept whose anchor file a commit in `<verified commit>..HEAD` touches
    (ancestry, not dates: a merged branch's older commits count), or that was edited after
    verification and not yet committed. A commit that also touches the concept is the concept
    being written alongside the code, not drift. A candidate is STALE when an anchor now fails
    or a line it matches is not in the verified commit's copy of the file, else TOUCHED. A
    missing or oversized anchor file is STALE whether or not anything touched it.
    """
    res: dict[str, tuple[str, str]] = {}
    pending: dict[str, tuple[list[Anchor], dict, str]] = {}
    for c in concepts:
        if c.error or not _current(c):  # a retired concept is not knowledge to keep fresh (OKF v0.3 §5.4)
            continue
        # Paths outside the repo (migrated container paths) have no git history to judge.
        anchors = [a for a in parse_anchors(c.body)[0] if _in_repo(root, a.path)]
        last = current_verification(c.meta)
        if not anchors:
            res[c.id] = ("UNANCHORED", "")
        elif not last and _verified_entries(c.meta):
            res[c.id] = ("UNVERIFIED", "verified only before the last content change")
        elif not last or not last.get("commit"):
            res[c.id] = ("UNVERIFIED", "no verified commit")
        else:
            pending[c.id] = (anchors, last, Path(os.path.relpath(c.path, root)).as_posix())
    if not pending:
        return res
    deadline = time.monotonic() + timeout

    def run(*args, check: bool = True):
        # The budget is the total: many fast calls never trip a per-call timeout.
        left = deadline - time.monotonic()
        if left <= 0:
            raise subprocess.TimeoutExpired("git", timeout)
        return git(root, *args, check=check, timeout=left)

    dirty = (_names(run("-c", "core.quotepath=false", "diff", "HEAD", "--name-only"))
             | _names(run("-c", "core.quotepath=false", "ls-files", "--others", "--exclude-standard")))
    paths = set().union(*({*(a.path for a in anchors), me} for anchors, _, me in pending.values()))

    raw_shas = sorted({str(last["commit"]) for _, last, _ in pending.values() if len(str(last["commit"])) >= 7})
    resolved: dict[str, str] = {}
    if raw_shas:
        left = deadline - time.monotonic()
        if left <= 0:
            raise subprocess.TimeoutExpired("git", timeout)
        cp = subprocess.run(
            ["git", "-C", str(root), "cat-file", "--batch-check=%(objecttype) %(objectname)"],
            input="\n".join(raw_shas) + "\n", capture_output=True, text=True, timeout=left, check=False,
        )
        for v, line in zip(raw_shas, cp.stdout.splitlines()):
            parts = line.split()
            if len(parts) == 2 and parts[0] == "commit":
                resolved[v] = parts[1]

    candidates = sorted(set(resolved.values()))
    base = run("merge-base", "--octopus", "HEAD", *candidates, check=False).strip() if candidates else ""
    if candidates:
        base_parents = run("show", "-s", "--format=%P", base, check=False).split() if base else []
        rev_args = ["HEAD", *(f"^{p}" for p in base_parents)]
        graph = [line.split() for line in run("rev-list", "--topo-order", "--parents", *rev_args).splitlines()]
    else:
        graph = []
    in_graph = {row[0] for row in graph}
    known = {v: (resolved[v] if v in resolved and resolved[v] in in_graph else None)
             for v in {str(last["commit"]) for _, last, _ in pending.values()}}
    present = sorted({sha for sha in known.values() if sha})
    if not base and present:
        base = run("merge-base", "--octopus", *present, check=False).strip()
    missing_at = [parse_ts(str(last.get("at", ""))) for _, last, _ in pending.values()
                  if not known[str(last["commit"])]]

    def touching(*rev: str) -> list[tuple[str, str, set[str]]]:
        # No pathspec: git matches many literal paths far slower than a set lookup here, and
        # --no-renames lists both sides of a rename, so a renamed-away anchor file counts.
        out: list[tuple[str, str, set[str]]] = []
        for line in run("-c", "core.quotepath=false", "log", "--no-renames",
                        "--format=@%H %cI", "--name-only", "HEAD", *rev).splitlines():
            if line.startswith("@"):
                sha, date = line[1:].split(" ", 1)
                out.append((sha, date, set()))
            elif line.strip() and out and line.strip().strip('"') in paths:
                out[-1][2].add(line.strip().strip('"'))
        return [c for c in out if c[2]]

    # Nothing a common ancestor of every verified commit holds can be in any <verified>..HEAD.
    base_commits = touching(f"^{base}") if base else touching()
    extra_commits: list[tuple[str, str, set[str]]] = []
    if base and missing_at:  # verified commits that left history fall back to dates
        since = min((a for a in missing_at if a), default=None)
        seen = {c[0] for c in base_commits}
        extra_commits = [c for c in (touching(f"--since={since.isoformat()}") if since else touching())
                         if c[0] not in seen]
    # contains[x]: bitmask of the touching commits x has in its history (itself included), so
    # "in <verified>..HEAD" is one mask test per commit instead of a git call per concept.
    bit = {sha: 1 << i for i, (sha, _, _) in enumerate(base_commits)}
    contains: dict[str, int] = {}
    for sha, *parents in reversed(graph):
        m = bit.get(sha, 0)
        for par in parents:
            m |= contains.get(par, 0)
        contains[sha] = m

    def raw(*args: str) -> subprocess.CompletedProcess:
        left = deadline - time.monotonic()
        if left <= 0:
            raise subprocess.TimeoutExpired("git", timeout)
        # bytes, not text=True: an undecodable blob must not crash the SessionStart digest
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, timeout=left, check=False)

    def blob_lines(rev: str, path: str) -> set[str]:
        return set(raw("show", f"{rev}:{path}").stdout.decode("utf-8", "replace").splitlines())

    file_cache: dict[str, str] = {}

    def judge(anchors: list[Anchor], full: str | None, me: str) -> str | None:
        """Why the anchors no longer back the concept, or None when each still passes and every
        line it matches is in the verified commit's copy (the touch left the claim alone), or in
        the copy at the commit the stamp landed in: capture stamps while the work is uncommitted,
        so the verified commit predates the code it checked and the wiki commit follows it. The
        EARLIEST such commit: a later concept-only commit (retag, relink) postdates any drift."""
        old: dict[str, set[str]] = {}
        own: list[str] = []  # [first commit after `full` on its ancestry path touching me, or ""]
        for a in anchors:
            if a.path not in file_cache:
                if problem := anchor_file_problem(root, a.path):
                    return problem
                file_cache[a.path] = (root.resolve() / a.path).resolve().read_text(encoding="utf-8", errors="replace")
            text = file_cache[a.path]
            ok, msg = eval_anchor(root, a, text=text)
            if not ok:
                return msg
            if full is None:
                return "verified commit left history, so its lines cannot be compared"
            if a.path not in old:
                old[a.path] = blob_lines(full, a.path)
            changed = sorted(_anchor_lines(a, text) - old[a.path])
            if changed and not own:
                landed = run("log", "--reverse", "--ancestry-path", "--format=%H", f"{full}..HEAD",
                             "--", me, check=False).split()
                own.append(landed[0] if landed else "")
            if changed and own[0]:
                changed = sorted(set(changed) - blob_lines(own[0], a.path))
            if changed:
                return f"matched line {changed[0].strip()!r} is not in {full[:7]}"
        return None

    all_commits = base_commits + extra_commits
    for cid, (anchors, last, me) in pending.items():
        files = {a.path for a in anchors}
        full = known[str(last["commit"])]
        mask = contains[full] if full else None
        at = parse_ts(str(last.get("at", "")))
        if gone := next(filter(None, (anchor_file_problem(root, f) for f in sorted(files))), None):
            res[cid] = ("STALE", gone)
            continue
        # An uncommitted anchor file is drift only if edited after verification; `at` is
        # whole seconds, so "after" means a later second than the stamp's.
        edited = sorted(f for f in files & dirty if (
            at is None or (root / f).stat().st_mtime >= at.timestamp() + 1))
        where = f"uncommitted change to {edited[0]}" if edited else ""
        for sha, date, touched in [] if edited else (base_commits if mask is not None else all_commits):
            hit = files & touched
            if not hit or me in touched:
                continue
            if mask is not None and mask & bit[sha]:
                continue  # already in the verified commit's history
            # A commit that left history (rebase, squash) falls back to committer dates.
            if mask is None and at is not None and datetime.fromisoformat(date) <= at:
                continue
            where = f"{sorted(hit)[0]} changed in {sha[:7]}"
            break
        if not where:
            res[cid] = ("FRESH", "")
        elif why := judge(anchors, full, me):
            res[cid] = ("STALE", f"{where}: {why}")
        else:
            res[cid] = ("TOUCHED", f"{where}; anchors hold")
    return res


def _anchor_lines(a: Anchor, text: str) -> set[str]:
    """The lines an anchor matches: what must survive unchanged for a touch to be harmless."""
    lines = text.splitlines()
    if a.kind == "symbol":
        return {line for line in lines if a.needle in line}
    starts = [text.count("\n", 0, m.start()) for m in re.finditer(a.needle, text, re.M)]
    return {lines[i] for i in starts if i < len(lines)}


def cmd_fresh(args) -> int:
    root, bundle = _root_and_bundle(args)
    concepts = load(bundle)
    if args.ids:
        concepts = [find(concepts, i) for i in args.ids]
    res = freshness(root, concepts)
    for cid in sorted(res):
        st, detail = res[cid]
        print(f"{st} {cid}" + (f" ({detail})" if detail else ""))
    counts = {s: sum(1 for v in res.values() if v[0] == s)
              for s in ("FRESH", "TOUCHED", "STALE", "UNANCHORED", "UNVERIFIED")}
    status("fresh", "ok", ", ".join(f"{n} {s.lower()}" for s, n in counts.items()))
    return 0


def cmd_todo(args) -> int:
    root, bundle = _root_and_bundle(args)
    concepts = load(bundle)
    first_error: dict[str, Finding] = {}
    for f in check_bundle(bundle, concepts):
        if f.level == "error":
            first_error.setdefault(f.id, f)
    res = freshness(root, [c for c in concepts if not c.error and c.id not in first_error])
    lines = [str(f) for _, f in sorted(first_error.items())]
    lines += [f"{st} {cid}" for cid, (st, _) in sorted(res.items())
              if st in ("STALE", "UNVERIFIED", "UNANCHORED")]
    for line in lines:
        print(line)
    status("todo", f"{len(lines)} concepts" if lines else "none")
    return 0


def cmd_anchor(args) -> int:
    root, bundle = _root_and_bundle(args)
    c = find(load(bundle), args.id)
    anchors, bad, none = parse_anchors(c.body)
    unparsed = [line for line in bad if malformed_anchor(line)]
    if not anchors and not unparsed:
        status("anchor", "none" if none else "missing", args.id)
        return 0 if none else 1
    for line in unparsed:
        print(f"UNPARSED {line}")
    broken = len(unparsed)
    for a in anchors:
        ok, msg = eval_anchor(root, a)
        broken += not ok
        print(("OK " if ok else "BROKEN ") + msg)
    if broken:
        status("anchor", "broken", f"{args.id} {broken}")
        return 1
    status("anchor", "confirmed", args.id)
    return 0


DUPCHECK_PATHS = (":(glob)**/*.md", ":(glob)**/*.rst", ":(glob)**/*.txt", "tests/", "test/",
                  ".github/", ".pre-commit-config.yaml", "justfile", "Makefile", "pyproject.toml")
DUPCHECK_MAX = 40
DUPCHECK_TERM_WORDS = 3


def cmd_dupcheck(args) -> int:
    """Grep the places a proposed concept is most often already stated, in one call."""
    root, _ = _root_and_bundle(args, need_bundle=False)
    for t in args.terms:  # -F matches a term literally, so a sentence never matches and reads "clean"
        if len(t.split()) > DUPCHECK_TERM_WORDS:
            raise OkfError(f"term {t!r} has {len(t.split())} words; pass terms of 1-{DUPCHECK_TERM_WORDS} "
                           "words (a symbol, a key, or a short phrase), each as its own argument")
    terms = [x for t in args.terms for x in ("-e", t)]
    base = ["grep", "--untracked", "-n", "-i", "-I", "-F", *terms]
    hits: list[str] = []
    if args.anchor:  # -B3: the comment above the matched line is where the fact usually sits
        if not (root / args.anchor).is_file():
            raise OkfError(f"anchor file {args.anchor} does not exist")
        hits += git(root, *base, "-B3", "--", args.anchor, check=False).splitlines()
    exclude = [f":(exclude){BUNDLE}/index.md"] + ([f":(exclude){args.anchor}"] if args.anchor else [])
    hits += git(root, *base, "--", *DUPCHECK_PATHS, *exclude, check=False).splitlines()
    for line in hits[:DUPCHECK_MAX]:
        print(line)
    if len(hits) > DUPCHECK_MAX:
        print(f"... {len(hits) - DUPCHECK_MAX} more lines; use more specific terms")
    matched = [m.group(1).lower() for m in map(re.compile(r"^.+?:\d+:(.*)$").match, hits) if m]
    for t in args.terms:
        print(f"term {t!r}: {sum(t.lower() in line for line in matched)} lines")
    status("dupcheck", "hits" if hits else "clean", f"{len(hits)} lines" if hits else "")
    return 0


def cmd_digest(args) -> int:
    root, bundle = _root_and_bundle(args)
    concepts = load(bundle)
    fresh = freshness(root, [c for c in concepts if not c.error])
    stale = {cid for cid, (st, _) in fresh.items() if st == "STALE"}
    sys.stdout.write(digest(concepts, check_bundle(bundle, concepts), stale, False))
    status("digest", "ok")
    return 0


# ---- move and migrate ---------------------------------------------------------------

def _retarget(target: str, bundle: str, orig_dir: str, new_dir: str, moved: dict[str, str],
              rebase: bool) -> str | None:
    """A link target or path field rewritten for a move, or None when it stays. A moved
    concept's new path keeps the `/` form if it had it; `rebase` re-anchors other relative
    targets to new_dir."""
    dest = None if target.startswith("#") else resolve_ref(Path(bundle), Path(orig_dir), target)
    if dest is None:
        return None
    dest, frag, absolute = os.path.normpath(dest), target.partition("#")[2], target.startswith("/")
    if dest in moved:
        dest = moved[dest]
    elif absolute or not rebase or orig_dir == new_dir:
        return None
    if absolute and os.path.commonpath([dest, bundle]) == bundle:
        rel = "/" + os.path.relpath(dest, bundle)
    else:
        rel = os.path.relpath(dest, new_dir)
        rel = rel if rel.startswith("../") else "./" + rel
    return rel + ("#" + frag if frag else "")


def _relink(c: Concept, bundle: str, orig_dir: str, new_dir: str, moved: dict[str, str],
            rebase: bool = True) -> int:
    """Point c's links and its superseded_by path field (OKF v0.3 §6.2) at moved concepts'
    new paths (see _retarget); `bundle` is the root `/` targets resolve from. Returns the count."""
    count = 0

    def sub(m):
        nonlocal count
        new = _retarget(m.group(2), bundle, orig_dir, new_dir, moved, rebase)
        if new is None:
            return m.group(0)
        count += 1
        return f"{m.group(1)}({new})"

    c.body = "".join(
        chunk if is_code else LINK_RE.sub(sub, chunk)
        for is_code, chunk in _split_fences(c.body)
    )
    sup = c.meta.get("superseded_by")
    if isinstance(sup, str) and (new := _retarget(sup, bundle, orig_dir, new_dir, moved, rebase)):
        c.meta["superseded_by"] = new
        count += 1
    return count


def move(bundle: Path, concepts: list[Concept], old: str, new: str) -> int:
    for seg in new.split("/"):
        if not SEGMENT_RE.match(seg):
            raise OkfError(f"id segment {seg!r} must match [a-z0-9][a-z0-9-]*")
    c = find(concepts, old)
    if c.error:
        raise OkfError(f"{old} has invalid frontmatter; fix it before moving")
    new_path = bundle / f"{new}.md"
    if new_path.exists():
        raise OkfError(f"{new} already exists")
    moved, b = {str(c.path.resolve()): str(new_path.resolve())}, str(bundle.resolve())
    relinked = 0
    for other in concepts:
        if other is c or other.error:
            continue
        d = str(other.path.parent.resolve())
        if _relink(other, b, d, d, moved):
            write(other)
            relinked += 1
    _relink(c, b, str(c.path.parent.resolve()), str(new_path.parent.resolve()), moved)
    old_path, c.path, c.id = c.path, new_path, new
    write(c)
    old_path.unlink()
    return relinked


TYPE_MAP = {"gotcha": "gotcha", "decision": "decision", "runbook": "runbook",
            "convention": "convention", "architecture": "architecture",
            "reference": "reference", "howto": "runbook"}
GREP_RE = re.compile(r"""grep(?:\s+-[A-Za-z]+)*\s+(?:'([^']+)'|"([^"]+)")\s+([^\s`'"#]+)""")
FILE_SYMBOL_RE = re.compile(r"`([\w./-]+\.\w+):([^`]+)`")


def legacy_anchor(root: Path, line: str) -> str | None:
    """The `- <path> :: <literal>` anchor a legacy verification line names (`grep '<literal>'
    <path>` or `<path>:<symbol>`), only when the path is in the repo and the anchor holds."""
    if g := GREP_RE.search(line):
        path, needle = g[3], g[1] or g[2]
    elif (f := FILE_SYMBOL_RE.search(line)) and not f[2].strip().isdigit():  # `path:42` is a line
        path, needle = f[1], f[2].strip()
    else:
        return None
    if os.path.isabs(path) and _in_repo(root, path):
        path = os.path.relpath(path, root.resolve())
    elif os.path.isabs(path):
        # Legacy lines name the checkout they were written in (/workspaces/<repo>/…), so the
        # same bundle must convert identically from any clone: take the longest suffix that is
        # a repo file; eval_anchor below still has to hold.
        parts = Path(path).parts[1:]
        path = next((str(Path(*parts[i:])) for i in range(len(parts))
                     if _in_repo(root, str(Path(*parts[i:]))) and (root / Path(*parts[i:])).is_file()),
                    path)
    a = Anchor(os.path.normpath(path), "symbol", needle)
    if "`" in needle or os.path.isabs(a.path) or not eval_anchor(root, a)[0]:
        return None
    return f"- `{a.path}` :: `{needle}`"


def _migrate_verify(body: str, root: Path) -> str:
    span = _section_span(body, "Verify")
    if span is None:
        return body.rstrip("\n") + "\n\n## Verify\n\n- none: migrated without a verification section\n"
    sec = verify_section(body) or ""
    anchors, legacy = [], []
    for line in sec.strip("\n").splitlines():
        s = line.strip()
        if a := legacy_anchor(root, s):
            anchors.append(a)
        elif s:
            legacy.append(line)
    new = "## Verify\n\n" + "\n".join(
        list(dict.fromkeys(anchors)) or ["- none: migrated from llm-wiki; see Legacy verification"]) + "\n"
    if legacy:
        new += "\n## Legacy verification\n\n" + "\n".join(legacy) + "\n"
    return _put_section(body, span, new)


def _fix_actor(by: str) -> str:
    return "process:okf-wiki-migrate" if by.endswith("/unknown") or not by else by


def _fix_ts(s: str) -> str:
    return s + "T00:00:00Z" if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s) else s


def _first_h1(body: str) -> str | None:
    """The first `# ` heading outside fenced code: a `# ` inside a fence is a comment."""
    fence = False
    for line in body.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        elif not fence and line.startswith("# ") and line[2:].strip():
            return line[2:].strip()
    return None


def migrate_concept(c: Concept, root: Path) -> tuple[dict, str, str | None]:
    """(meta, body, review note or None)."""
    meta = dict(c.meta)
    if not str(meta.get("description") or "").strip() and str(meta.get("one-line") or "").strip():
        meta["description"] = meta.pop("one-line")  # llm-wiki's name for the one-sentence claim
    raw = str(meta.get("type", "")).strip().lower()
    meta["type"] = TYPE_MAP.get(raw, raw)
    note = None if raw in TYPE_MAP else f"type {raw!r} needs a manual choice among {', '.join(TYPES)}"
    if not str(meta.get("title", "")).strip():  # llm-wiki often kept the title only as the H1
        meta["title"] = _first_h1(c.body) or c.id.split("/")[-1].replace("-", " ")
    gen = meta.get("generated")
    if isinstance(gen, dict):
        meta["generated"] = {**gen, "by": _fix_actor(str(gen.get("by", ""))),
                             **({"at": _fix_ts(str(gen["at"]))} if "at" in gen else {})}
    else:
        meta["generated"] = {"by": "process:okf-wiki-migrate", "at": now_utc()}
    if "verified" in meta:
        meta["verified"] = [{**e, "by": _fix_actor(str(e.get("by", ""))),
                             **({"at": _fix_ts(str(e["at"]))} if "at" in e else {})}
                            for e in _verified_entries(meta) if isinstance(e, dict)]
    return meta, _migrate_verify(c.body, root), note


def migration_id(cid: str) -> str:
    return "/".join(re.sub(r"[^a-z0-9-]+", "-", seg.lower()).strip("-") or "x"
                    for seg in cid.split("/"))


def cmd_mv(args) -> int:
    _, bundle = _root_and_bundle(args)
    n = move(bundle, load(bundle), args.old, args.new)
    write_indexes(bundle)
    status("mv", "ok", f"{args.old} -> {args.new} ({n} files relinked)")
    return 0


WIKILINK_RE = re.compile(r"\[\[([^\]|#]+)([|#][^\]]*)?\]\]")


def _commit_before(root: Path, at: str, cache: dict[str, str]) -> str:
    """The commit HEAD had at `at`: what a verification stamped then was checked against."""
    if at not in cache:
        cache[at] = git(root, "rev-list", "-1", f"--before={at}", "HEAD", check=False).strip()
    return cache[at]


def legacy_to_anchors(root: Path, body: str) -> tuple[str, list[str]]:
    """(body, anchors added): every Legacy verification line that names a holding anchor moves
    into `## Verify`, which then drops its `- none:` placeholder. Idempotent."""
    leg = _section_span(body, "Legacy verification")
    ver = _section_span(body, "Verify")
    if not leg or not ver:
        return body, []
    lines = body[leg[0]:leg[1]].splitlines()[1:]
    have = {line.strip() for line in verify_section(body).splitlines()}
    keep, moved = [], []
    for line in lines:
        a = legacy_anchor(root, line.strip()) if line.strip() else None
        if a is None:
            keep.append(line)
        elif a not in have and a not in moved:
            moved.append(a)
    if len(keep) == len(lines):
        return body, []
    verify = [line for line in verify_section(body).strip("\n").splitlines()
              if not (moved and ANCHOR_NONE.match(line.strip()))]
    rest = "\n".join(keep).strip("\n")
    leg_text = "## Legacy verification\n\n" + rest if rest.strip() else None
    ver_text = "## Verify\n\n" + "\n".join([*verify, *moved]).strip("\n")
    # The later section first, so the earlier span still points at the right text.
    for span, text in sorted([(leg, leg_text), (ver, ver_text)], key=lambda e: -e[0][0]):
        body = _put_section(body, span, text)
    return body, moved


def cmd_anchors_from_legacy(args) -> int:
    root, bundle = _root_and_bundle(args)
    added, touched = 0, 0
    for c in load(bundle):
        if c.error:
            continue
        body, moved = legacy_to_anchors(root, c.body)
        if body == c.body:
            continue
        for a in moved:
            print(f"ANCHOR {c.id} {a}")
        added, touched = added + len(moved), touched + 1
        if not args.dry_run:
            c.body = body
            write(c)
    status("migrate", "dry-run" if args.dry_run else "ok", f"{added} anchors from legacy in {touched} concepts")
    return 0


def cmd_migrate(args) -> int:
    if args.anchors_from_legacy and args.source:
        raise OkfError("--anchors-from-legacy upgrades this repo's .wiki/ in place and takes no "
                       "source directory; run it without one")
    if args.anchors_from_legacy:
        return cmd_anchors_from_legacy(args)
    if not args.source:
        raise OkfError("give a source directory, or --anchors-from-legacy")
    root, bundle = _root_and_bundle(args, need_bundle=False)
    src = Path(args.source).resolve()
    if not src.is_dir():
        raise OkfError(f"{src} is not a directory")
    migrated, review, skipped = 0, 0, 0
    concepts = load(src)
    moved = {str(c.path.resolve()): str((bundle / f"{migration_id(c.id)}.md").resolve())
             for c in concepts if not c.error}
    # llm-wiki linked concepts as [[id]] too; those follow a renamed id like path links do.
    renamed = {c.id: migration_id(c.id) for c in concepts if not c.error and migration_id(c.id) != c.id}
    commit_at: dict[str, str] = {}
    planned: set[str] = set()
    for c in concepts:
        if c.error:
            print(f"SKIPPED {c.id} (invalid frontmatter: {c.error})")
            skipped += 1
            continue
        nid = migration_id(c.id)
        target = bundle / f"{nid}.md"
        if target.exists() or nid in planned:
            print(f"SKIPPED {c.id} ({nid} already exists)")
            skipped += 1
            continue
        planned.add(nid)
        meta, body, note = migrate_concept(c, root)
        new = Concept(nid, target, meta, body)
        _relink(new, str(src), str(c.path.parent.resolve()), str(target.parent.resolve()),
                moved, rebase=False)
        new.body = WIKILINK_RE.sub(lambda m: f"[[{renamed.get(m[1], m[1])}{m[2] or ''}]]", new.body)
        for e in meta.get("verified") or []:
            if not e.get("commit") and e.get("at"):
                sha = _commit_before(root, str(e["at"]), commit_at)
                if sha:
                    e["commit"] = sha[:12]  # the form stamp writes (head_commit)
        if not args.dry_run:
            write(new)
        print(f"MIGRATED {c.id} -> {nid}" + (f" (NEEDS REVIEW: {note})" if note else ""))
        migrated += 1
        review += note is not None
    if not args.dry_run and migrated:
        write_indexes(bundle)
    status("migrate", "dry-run" if args.dry_run else "ok",
           f"{migrated} migrated, {review} need review, {skipped} skipped")
    return 0


# ---- reflect bookkeeping and stats --------------------------------------------------

def state_dir(root: Path) -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "okf-wiki" / hashlib.sha1(str(root).encode()).hexdigest()[:12]


def _reflect_file(root: Path) -> Path:
    return state_dir(root) / "reflect.json"


def _load_state(f: Path) -> dict | None:
    """None when absent or unreadable: a truncated state file must not disable the hooks."""
    try:
        st = json.loads(f.read_text())
    except (OSError, ValueError):
        return None
    return st if isinstance(st, dict) else None


def _save_state(f: Path, st: dict) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(st))
    os.replace(tmp, f)


def reflect_tick(root: Path, count: bool = True) -> bool:
    """Count one session (unless `count` is false); True when a reflect run is due."""
    f = _reflect_file(root)
    st = _load_state(f) or {}
    st = {"last": st.get("last") if isinstance(st.get("last"), str) else None,
          "sessions": (st.get("sessions") if isinstance(st.get("sessions"), int) else 0) + count}
    if count:
        _save_state(f, st)
    if st["sessions"] >= REFLECT_SESSIONS:
        return True
    last = parse_ts(st["last"]) if st["last"] else None
    return last is not None and (datetime.now(timezone.utc) - last).days >= REFLECT_DAYS


def reflect_mark(root: Path) -> None:
    _save_state(_reflect_file(root), {"last": now_utc(), "sessions": 0})


def transcripts_db() -> Path:
    if os.environ.get("AGENT_TRANSCRIPT_DIR"):
        base = Path(os.environ["AGENT_TRANSCRIPT_DIR"]).expanduser()
    else:
        cache = os.environ.get("XDG_CACHE_HOME")
        base = (Path(cache).expanduser() if cache else Path.home() / ".cache") / "agent-transcripts"
    return base / "transcripts.db"


CITE_RE = re.compile(r"(?:concept:|`)([a-z0-9][a-z0-9/-]*)`?")
RECEIPT_RE = re.compile(r"wiki: ([+~✗-])\s*(\S*)")
# Claude Code's Read, pi's and dsh's read, plus read_file and view for other harnesses.
READ_TOOLS = ("Read", "read", "read_file", "view")
CONCEPT_PATH_RE = re.compile(re.escape(BUNDLE) + r"/([a-z0-9][a-z0-9/-]*)\.md")


def transcript_stats(root: Path, days: int, known_ids: set[str] | None = None) -> dict:
    import sqlite3

    db = transcripts_db()
    if not db.exists():
        return {"available": False, "reason": f"no transcript index at {db}; run the agent-transcripts ingest skill"}
    with contextlib.closing(sqlite3.connect(f"file:{db}?mode=ro", uri=True)) as conn:
        since = datetime.now(timezone.utc).timestamp() - days * 86400
        since_iso = datetime.fromtimestamp(since, timezone.utc).isoformat()
        like = str(root).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"
        sessions = {sid for (sid,) in conn.execute(
            "SELECT id FROM sessions WHERE kind = 'main' AND (cwd = ? OR cwd LIKE ? ESCAPE '\\') "
            "AND (started_at IS NULL OR started_at >= ?)", (str(root), like, since_iso))}

        # The agent's own words: injected text (skill bodies, the digest) quotes receipt and GAP formats.
        own = "m.role = 'assistant' AND COALESCE(m.injected, 0) = 0"

        def hits(fts: str, needle: str, where: str = "1") -> list[tuple[int, str]]:
            rows = conn.execute(
                "SELECT m.session_id, m.text FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid "
                f"WHERE messages_fts MATCH ? AND instr(m.text, ?) > 0 AND {where}", (fts, needle))
            return [(sid, text) for sid, text in rows if sid in sessions]

        digest_rows = hits('"okf wiki digest"', "okf-wiki:digest")
        gap_rows = hits('"GAP"', "GAP:", own)
        receipt_rows = hits('"wiki"', "wiki: ", own)
        # Citations: a concept referenced as `concept:<id>` or backticked `<id>`, matched against the
        # known concept ids so code identifiers do not count; system and injected rows (standing
        # text, the digest) are not the agent consulting anything. A Read of a concept file counts
        # as a citation too. A bounded scan over the window sessions only, never the whole index.
        cited: dict[str, int] = {}
        read: dict[str, int] = {}
        cite_sessions: set[int] = set()
        read_sessions: set[int] = set()
        reading_sessions: set[int] = set()
        qmarks = ",".join("?" * len(sessions))
        if sessions and known_ids is not None:
            rows = conn.execute(
                f"SELECT m.session_id, m.text FROM messages m WHERE m.session_id IN ({qmarks}) "
                "AND m.role IS NOT 'system' AND COALESCE(m.injected, 0) = 0 "
                "AND (instr(m.text, '`') > 0 OR instr(m.text, 'concept:') > 0)",
                tuple(sessions))
            for sid, text in rows:
                for cid in CITE_RE.findall(text):
                    if cid in known_ids:
                        cited[cid] = cited.get(cid, 0) + 1
                        cite_sessions.add(sid)
        if sessions:
            rows = conn.execute(
                "SELECT m.session_id, t.arguments FROM tool_calls t JOIN messages m ON m.id = t.message_id "
                f"WHERE m.session_id IN ({qmarks}) AND t.name IN ({','.join('?' * len(READ_TOOLS))})",
                (*sessions, *READ_TOOLS))
            for sid, args in rows:
                reading_sessions.add(sid)
                if f"{BUNDLE}/" in (args or ""):
                    read_sessions.add(sid)
                for cid in dict.fromkeys(CONCEPT_PATH_RE.findall(args or "")):
                    if cid.rsplit("/", 1)[-1] != "index" and (known_ids is None or cid in known_ids):
                        read[cid] = read.get(cid, 0) + 1
    for cid, n in read.items():
        cited[cid] = cited.get(cid, 0) + n
    receipts = {"+": 0, "~": 0, "✗": 0, "-": 0}
    for _, text in receipt_rows:
        for kind, token in RECEIPT_RE.findall(text):
            if token.rsplit("/", 1)[-1] != "<id>":  # a quoted receipt format, not a receipt
                receipts[kind] += 1
    digest_sessions = {sid for sid, _ in digest_rows}
    digest_visible = bool(digest_sessions) or not sessions
    consulted = (cite_sessions | read_sessions) & (digest_sessions if digest_visible else sessions)
    return {
        "available": True,
        "sessions": len(sessions),
        "digest_sessions": len(digest_sessions),
        "digest_visible": digest_visible,
        "capabilities": {"digest_visible": digest_visible, "reads": bool(reading_sessions)},
        "consulted_sessions": len(consulted),
        "cited": cited,
        "read": read,
        "gaps": sum(text.count("GAP:") for _, text in gap_rows),
        "receipts": {"created_or_updated": receipts["+"], "healed": receipts["~"], "failed": receipts["✗"],
                     "deprecated": receipts["-"]},
    }


def git_stats(root: Path, days: int) -> dict:
    def names(flt: str) -> list[str]:
        out = git(root, "-c", "core.quotepath=false", "log", f"--since={days}.days",
                  f"--diff-filter={flt}", "--name-only", "--format=", "--", f"{BUNDLE}/", check=False)
        return sorted({Path(p).with_suffix("").as_posix()[len(BUNDLE) + 1:]
                       for p in out.splitlines()
                       if p.endswith(".md") and Path(p).name not in ("index.md", "log.md")})

    return {"added": names("A"), "deleted": names("D")}


def stats(root: Path, bundle: Path, days: int) -> dict:
    concepts = load(bundle)
    fresh = freshness(root, concepts)
    by_state: dict[str, int] = {}
    for st, _ in fresh.values():
        by_state[st] = by_state.get(st, 0) + 1
    ids = [c.id for c in _indexable(concepts) if _current(c)]
    t = transcript_stats(root, days, set(ids))
    return {
        "window_days": days,
        "concepts": len(ids),
        "deprecated": sum(1 for c in concepts if c.meta.get("status") == "deprecated"),
        "freshness": by_state,
        "git": git_stats(root, days),
        "transcripts": t,
        "never_cited": sorted(set(ids) - set(t.get("cited", {}))) if t.get("available") else None,
    }


def cmd_stats(args) -> int:
    root, bundle = _root_and_bundle(args)
    print(json.dumps(stats(root, bundle, args.days), indent=2, sort_keys=True))
    if args.mark:
        reflect_mark(root)
    status("stats", "ok", "marked" if args.mark else "")
    return 0


# ---- hooks --------------------------------------------------------------------------

NUDGE = ("okf-wiki: before you finish, did this work teach something durable and non-obvious "
         "(a gotcha, decision, runbook step, convention, architecture or reference fact that "
         "grepping the code will not reveal)? If yes, use the okf-wiki capture skill, which "
         "briefs the scribe in the background, and print its receipt. If not, finish normally; "
         "no reply about the wiki is needed. Do not re-verify ⚠ concepts now; tend heals them "
         "in bulk. One more reminder follows only if you push this branch without capturing.")


RENUDGE = ("okf-wiki: this branch is pushed and no .wiki/ change followed the earlier capture nudge. "
           "If you deferred a capture (\"when the PR lands\"), brief the scribe now, before your "
           "final report; otherwise finish normally with no reply about the wiki.")
WIKI_COMMIT = ("okf-wiki: .wiki/ has uncommitted concept changes while the work itself is "
               "committed. Once the scribes' receipts are in, commit .wiki/ on this branch so the "
               "knowledge ships with the work that taught it.")
WIKI_MISSING = ("okf-wiki: WIKI MISSING — git tracks .wiki/ but this working tree has no .wiki/ "
                "directory, so the digest and capture nudges are off. Restore it "
                "(git checkout -- .wiki) or commit its removal.")
# A turn ending on a handoff-packet decision menu waits on the user: a block re-wakes the agent,
# which then answers its own menu. Same pattern as the fleet's verify-claims Stop hook.
DECISION_MENU_RE = re.compile(r"🔀\W{0,4}Decisions\b|⚡\W{0,4}Quick answers\b")


def _event_repo(ev: dict) -> Path | None:
    return repo_root(Path(ev.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()))


def _event_root(ev: dict) -> Path | None:
    root = _event_repo(ev)
    return root if root and (root / BUNDLE).is_dir() else None


FRESH_BUDGET = 1.5  # seconds of the SessionStart hook's 5 s timeout
FRESH_LOGIC_VERSION = 3  # bump whenever freshness() classifies differently: it invalidates cached results


def cached_freshness(root: Path, concepts: list[Concept], tree: dict) -> dict[str, tuple[str, str]]:
    """freshness(), memoised in state_dir: keyed by HEAD, the dirty-tree fingerprints (which
    cover uncommitted anchor and concept edits) and every generated and verified stamp, so a repeat start
    on an unchanged repo is one file read."""
    stamps = json.dumps([[c.id, _verified_entries(c.meta), c.meta.get("generated")] for c in concepts],
                        sort_keys=True)
    key = hashlib.sha1("\0".join((str(FRESH_LOGIC_VERSION), tree["head"], tree["fp"], tree["wiki_fp"],
                                  stamps)).encode()).hexdigest()
    f = state_dir(root) / "fresh.json"
    st = _load_state(f)
    if st and st.get("key") == key and isinstance(st.get("res"), dict):
        return {cid: (v[0], v[1]) for cid, v in st["res"].items()}
    res = freshness(root, concepts, timeout=FRESH_BUDGET)
    _save_state(f, {"key": key, "res": res})
    return res


def hook_session_start(ev: dict) -> str | None:
    if ev.get("agent_id"):
        return None
    root = _event_repo(ev)
    if root is None:
        return None
    if not (root / BUNDLE).is_dir():
        if not git(root, "ls-files", "--", BUNDLE, check=False).strip():
            return None
        text = WIKI_MISSING
    else:
        bundle = root / BUNDLE
        # A main checkout is shared: rewrite its index only on the Stop hook's terms (uncommitted
        # .wiki/ edits or no index) and never with linked worktrees, so a format bump in a newer
        # okf.py never dirties a clean main.
        git_dir, common = (git(root, "rev-parse", "--path-format=absolute", flag, check=False).strip()
                           for flag in ("--git-dir", "--git-common-dir"))
        worktrees = git(root, "worktree", "list", "--porcelain", check=False).count("worktree ")
        needs_index = (not (bundle / "index.md").exists()
                       or bool(git(root, "status", "--porcelain", "--", BUNDLE, check=False).strip()))
        if git_dir == common and (worktrees > 1 or not needs_index):
            concepts = load(bundle)
        else:
            _, concepts = _write_indexes(bundle)
        findings = check_bundle(bundle, concepts, check_index=False)
        tree = _tree_state(root)[0]
        try:
            fresh = cached_freshness(root, [c for c in concepts if not c.error], tree)
            stale = {cid for cid, (st, _) in fresh.items() if st == "STALE"}
        except (OkfError, subprocess.TimeoutExpired):
            stale = None
        # A resume or compaction continues a session; it is not a new one to count.
        due = reflect_tick(root, count=ev.get("source") not in ("resume", "compact"))
        text = digest(concepts, findings, stale, due)
        sf = _session_file(root, ev)
        if sf and _load_state(sf) is None:  # a resume keeps the baseline its session started from
            _save_state(sf, {**tree, "since": int(time.time())})
    return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                              "additionalContext": text}})


def _porcelain_path(line: str) -> str:
    p = line[3:]
    if " -> " in p:
        p = p.split(" -> ", 1)[1]
    return p.strip().strip('"')


def _session_file(root: Path, ev: dict) -> Path | None:
    """None without a session id: one shared file would let sessions dedupe each other's nudges."""
    if not ev.get("session_id"):
        return None
    sid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(ev["session_id"]))
    return state_dir(root) / f"session-{sid}.json"


def _fingerprint(root: Path, lines: list[str]) -> str:
    parts = []
    for line in sorted(lines):
        try:  # size+mtime: editing a file that was already dirty keeps its porcelain line
            s = (root / _porcelain_path(line)).stat()
            parts.append(f"{line}\0{s.st_size}\0{s.st_mtime_ns}")
        except OSError:
            parts.append(line)
    return hashlib.sha1("\n".join(parts).encode()).hexdigest() if parts else ""


def _tree_state(root: Path) -> tuple[dict, set[str]]:
    """({head, fp, wiki_fp}, every dirty path); a clean side fingerprints as ""."""
    head = git(root, "rev-parse", "HEAD", check=False).strip()
    porcelain = [line for line in git(root, "-c", "core.quotepath=false", "status", "--porcelain",
                                      "--untracked-files=all", check=False).splitlines() if line.strip()]
    wiki, work, dirty = [], [], set()
    for line in porcelain:
        p = _porcelain_path(line)
        dirty.add(p)
        (wiki if p.startswith(BUNDLE + "/") else work).append(line)
    return {"head": head, "fp": _fingerprint(root, work), "wiki_fp": _fingerprint(root, wiki)}, dirty


PIN_RE = re.compile(r"\bv?\d+(?:\.\d+)+(?:[-+][0-9A-Za-z.-]+)?\b|\b[0-9a-f]{7,40}\b")


def _pins_only(diff: str) -> bool:
    """True when a `-U0` diff only swaps version numbers or commit shas (a pin or ref bump):
    every removed line has an added twin once those tokens are masked."""
    removed, added, hunk = [], [], False
    for line in diff.splitlines():
        if line.startswith("diff "):
            hunk = False
        elif line.startswith("@@"):
            hunk = True
        elif line.startswith("Binary files"):
            return False
        elif hunk and line[:1] in "+-":
            (added if line[0] == "+" else removed).append(PIN_RE.sub("\0", line[1:]))
    return bool(removed) and sorted(removed) == sorted(added)


def _upstream_default(root: Path) -> str | None:
    """origin's default branch (origin/HEAD, else origin/main or origin/master), if fetched."""
    head = git(root, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD", check=False).strip()
    for ref in ([head] if head else []) + ["origin/main", "origin/master"]:
        if git(root, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}", check=False).strip():
            return ref
    return None


def _own_commits(root: Path, old: str, new: str, since: int) -> int | None:
    """This session's non-merge commits in old..new that are work; None when `new` does not
    descend from `old` (a checkout or rebase, not work). Not work: commits the upstream default
    branch already has (a pull, or main merged in — often the user's other sessions, same
    email), and commits that touch only .wiki/ or only bump version pins/refs."""
    if old and subprocess.run(["git", "-C", str(root), "merge-base", "--is-ancestor", old, new],
                              capture_output=True).returncode:
        return None
    me = git(root, "config", "user.email", check=False).strip()
    upstream = _upstream_default(root)
    n = 0
    for line in git(root, "log", "--no-merges", "--format=%H %ce %ct", f"{old}..{new}" if old else new,
                    *(["--not", upstream] if upstream else []), check=False).splitlines():
        sha, email, ct = line.rsplit(" ", 2)
        if email != me or int(ct) < since:
            continue
        diff = git(root, "show", "--format=", "-U0", "--no-color", "--no-ext-diff", sha,
                   "--", ".", f":(exclude){BUNDLE}", check=False)
        n += bool(diff.strip()) and not _pins_only(diff)
    return n


def _dirty_invalid(root: Path, concepts: list[Concept], dirty: set[str]) -> list[str]:
    """ids of dirty concepts that still fail `okf.py validate` (an unfilled `<fill:` skeleton
    mid-write, most often) — a scribe in flight, not something to commit, revert or delete."""
    out = []
    for c in concepts:
        rel = Path(os.path.relpath(c.path, root)).as_posix()
        if rel in dirty and any(f.level == "error" for f in check_concept(c)):
            out.append(c.id)
    return sorted(out)


def hook_stop(ev: dict) -> str | None:
    if ev.get("agent_id") or ev.get("stop_hook_active"):
        return None
    root = _event_root(ev)
    if root is None:
        return None
    bundle = root / BUNDLE
    now, dirty = _tree_state(root)
    concepts: list[Concept] | None = None
    if now["wiki_fp"] or not (bundle / "index.md").exists():
        changed, concepts = _write_indexes(bundle)
        if changed:
            now, dirty = _tree_state(root)
    if os.environ.get("OKF_WIKI_NUDGE", "").strip().lower() == "off":
        return None
    if DECISION_MENU_RE.search(str(ev.get("last_assistant_message") or "")):
        return None  # state untouched, so the nudge comes at the next stop, after the user's reply
    sf = _session_file(root, ev)
    cutoff = time.time() - STATE_TTL_DAYS * 86400
    for old in state_dir(root).glob("session-*.json"):
        try:  # a concurrent Stop hook may sweep the same file first
            if old.stat().st_mtime < cutoff:
                old.unlink(missing_ok=True)
        except FileNotFoundError:
            pass
    if sf is None:  # no id, no dedupe: a harness that also omits stop_hook_active would block forever
        return None
    # No baseline (no SessionStart seen, or it was unreadable): judge against a clean tree.
    st = _load_state(sf) or {**now, "fp": "", "since": int(time.time())}
    work = False
    if now["head"] and now["head"] != st.get("head"):
        work = bool(_own_commits(root, str(st.get("head") or ""), now["head"], int(st.get("since") or 0)))
        st.update(head=now["head"], fp=now["fp"], dirty_nudged=False)
    elif now["fp"] and now["fp"] != st.get("fp") and not st.get("dirty_nudged"):
        outside = ("--", ".", f":(exclude){BUNDLE}")
        work = bool(git(root, "ls-files", "--others", "--exclude-standard", *outside, check=False).strip()
                    ) or not _pins_only(git(root, "diff", "HEAD", "-U0", "--no-color", "--no-ext-diff",
                                            *outside, check=False))
        st["dirty_nudged"] = work  # a pins-only diff must not silence the next real edit
    # One capture nudge per branch per session: committing, merging or further edits on a branch
    # already nudged are the same work, and every forced turn after the first was a no-op.
    nudge_heads = st.get("nudge_head", {})
    branch = git(root, "rev-parse", "--abbrev-ref", "HEAD", check=False).strip() if work or nudge_heads else ""
    reason: str | None = None
    if work and branch not in st.get("nudged", []):
        reason = NUDGE
        st["nudged"] = [*st.get("nudged", []), branch]
        st["nudge_head"] = {**nudge_heads, branch: now["head"]}
    elif (branch in nudge_heads and branch not in st.get("renudged", [])
          and git(root, "rev-parse", "-q", "--verify", "@{u}", check=False).strip() == now["head"]
          and now["wiki_fp"] == st.get("wiki_fp")
          and not git(root, "diff", "--name-only", nudge_heads[branch], "HEAD", "--", BUNDLE, check=False).strip()):
        # Pushed, and the nudge was not followed by a capture: the final report is next, which is
        # where a deferred capture ("when the PR lands") used to get dropped.
        reason = RENUDGE
        st["renudged"] = [*st.get("renudged", []), branch]
    elif (now["wiki_fp"] and not now["fp"] and now["wiki_fp"] != st.get("wiki_fp")
          and now["wiki_fp"] != st.get("wiki_nudged")):
        if concepts is None:
            concepts = load(bundle)
        if not _dirty_invalid(root, concepts, dirty):
            # A dirty concept that still fails validate is a scribe mid-write, not something to
            # nudge about — every harness's Stop hook forces a turn to steer a block, so nudging
            # here would busy-loop the agent for the scribe's whole 2-5 minute run. Emit nothing;
            # the nudge fires naturally once the concept validates and its fingerprint moves.
            reason = WIKI_COMMIT
            st["wiki_nudged"] = now["wiki_fp"]
    _save_state(sf, st)
    return json.dumps({"decision": "block", "reason": reason}) if reason else None


def run_hook(fn) -> int:
    try:
        raw = sys.stdin.read()
        out = fn(json.loads(raw) if raw.strip() else {})
        if out:
            print(out)
    except Exception as e:  # a hook must never wedge the session: fail open, loudly
        print(f"okf-wiki: {fn.__name__} failed: {e} (run okf.py validate in this repo)", file=sys.stderr)
    return 0


# ---- CLI ----------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="okf.py", description="okf-wiki: deterministic operations on <repo>/.wiki/")
    p.add_argument("--root", help="repository root (default: the git toplevel of the cwd)")
    sub = p.add_subparsers(dest="verb", required=True)
    parsers = {}

    def verb(name, fn, *positional, **flags):
        s = parsers[name] = sub.add_parser(name)
        for a in positional:
            name, kw = (a, {"nargs": "*"} if a == "ids" else {}) if isinstance(a, str) else a
            s.add_argument(name, **kw)
        for flag, kw in flags.items():
            s.add_argument(flag.replace("_", "-"), **kw)
        s.set_defaults(fn=fn)

    verb("fanout", cmd_fanout, __fanout={"type": int})
    verb("validate", cmd_validate, "ids")
    verb("index", cmd_index)
    verb("new", cmd_new, "type", "slug", __title={}, __force={"action": "store_true"},
         __check={"action": "store_true"})
    verb("stamp", cmd_stamp, "id", __by={},
         __generated={"action": "store_true"}, __verified={"action": "store_true"},
         __human_confirmed={"action": "store_true"})
    verb("digest", cmd_digest)
    verb("fresh", cmd_fresh, "ids")
    verb("todo", cmd_todo)
    verb("anchor", cmd_anchor, "id")
    verb("dupcheck", cmd_dupcheck, ("terms", {"nargs": "+"}), __anchor={})
    verb("mv", cmd_mv, "old", "new")
    verb("tags", cmd_tags, ("tags", {"nargs": "*"}), __suggest={"action": "store_true"})
    verb("retag", cmd_retag, "old", ("new", {"nargs": "?"}), __drop={"action": "store_true"})
    verb("migrate", cmd_migrate, ("source", {"nargs": "?"}), __dry_run={"action": "store_true"},
         __anchors_from_legacy={"action": "store_true"})
    verb("stats", cmd_stats, __days={"type": int, "default": 60}, __mark={"action": "store_true"})
    verb("hook-session-start", lambda _: run_hook(hook_session_start))
    verb("hook-stop", lambda _: run_hook(hook_stop))
    args, extra = p.parse_known_args(argv)
    if extra:  # name the verb's own flags, not the top-level usage, so a guessed flag self-corrects
        parsers[args.verb].error(f"unrecognized arguments: {' '.join(extra)}")
    try:
        return args.fn(args)
    except OkfError as e:
        msg = " ".join(str(e).split())  # one line: skills act on the last line (git errors wrap)
        print(f"okf: {args.verb} refused {msg}", file=sys.stderr)
        status(args.verb, "refused", msg)
        return 2


if __name__ == "__main__":
    sys.exit(main())
