"""Example adapter: one docker compose project as a leased resource.

Copy it to $SWITCHBOARD_HOME/adapters/ (default ~/.switchboard/adapters/) and set the three names.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

RESOURCE = "dev-stack"  # the lease's name
PROJECT = "myapp"  # the compose project (`docker compose ls`)
MARKER = "docker-compose.yml"  # a file at the root of each checkout that can run the stack

_START = r"(^|[;&|(\n])\s*(\w+=\S*\s+)*"  # where a command starts, after any VAR=value
_OPTIONS = r"(\s+-\S+(\s+[^-\s]\S*)?)*"
CHANGES = re.compile(_START + r"(make\s+(up|down|restart)\b"
                     r"|docker\s+compose" + _OPTIONS + r"\s+(up|down|start|stop|restart|kill|rm)\b)")
MIGRATES = re.compile(_START + r"(uv\s+run\s+|docker\s+compose\s+(exec|run)\s[^;&|\n]*\s)?(\S*/)?alembic\s+(upgrade|downgrade|stamp)\b")
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n(?:.*?\n)?[ \t]*\2[ \t]*(?=\n|$)", re.S)
# Text that is no command: an escaped character, a quoted string, a comment.
_QUOTED = re.compile(r"""\\[\s\S]|'[^']*'|"(?:[^"\\]|\\[\s\S])*"|(?<!\S)#[^\n]*""")
_RUNS_IT = re.compile(r"(\b(ba|z)?sh(\s+-\S+)*\s+-\w*c|\beval)\s+$")  # but `bash -c "…"` runs its string


def _unquoted(m: re.Match) -> str:
    before = m.string[max(0, m.start() - 80):m.start()]
    return f"\n{m[0][1:-1]}\n" if m[0][0] in "'\"" and _RUNS_IT.search(before) else " "


def applies(cwd: str) -> bool:
    return any((p / MARKER).is_file() for p in (Path(cwd), *Path(cwd).parents))


def classify(command: str) -> str | None:
    """Runs before every Bash call: match text, start nothing."""
    command = _QUOTED.sub(_unquoted, _HEREDOC.sub(r"\3", command))
    if MIGRATES.search(command):
        return "migrates"
    return "starts or stops" if CHANGES.search(command) else None


def probe() -> dict:
    """What runs, and from which checkout. An exception counts as "can't tell"."""
    fmt = '{{.Names}}\t{{.Label "com.docker.compose.project.working_dir"}}'
    out = subprocess.run(["docker", "ps", "--filter", f"label=com.docker.compose.project={PROJECT}", "--format", fmt],
                         capture_output=True, text=True, timeout=5, check=True).stdout
    rows = [line.split("\t") for line in out.splitlines()]
    served = sorted({where for _, where in rows if where})
    summary = f"{len(rows)} container(s) from {', '.join(served) or 'an unknown checkout'}" if rows else "not running"
    return {"running": bool(rows), "summary": summary, "served_from": served, "facts": {}}
