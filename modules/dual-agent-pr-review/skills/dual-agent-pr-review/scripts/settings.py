"""The user's settings, and what holds without them. review.py imports this file and dual_review.sh runs it, so a
default stands nowhere else. A flag wins over the environment, that over the file, and the file over what stands here."""

import json
import os
import shlex
import sys
from pathlib import Path

FILE = Path.home() / ".claude/dual-review/settings.json"
DEFAULTS = {
    "peer": "",  # codex, sonnet or agy for every review; empty: picked for each PR
    "claude_model": "opus", "claude_effort": "medium",
    "sonnet_model": "sonnet", "sonnet_effort": "high",  # the second reviewer when that is a Claude model too
    "codex_model": "gpt-6.2-sol", "codex_effort": "medium",
    "agy_model": "gemini-4-neon-medium",  # its effort is part of the name
    "label": "[AI-Review]",  # in front of every comment on a line
    "closing": "",  # the last sentence of a review that has comments
    "runs": "~/.claude/dual-review/runs",
    "worktrees": "~/.cache/dual-review/worktrees",  # checkouts of the PRs, removed when a review is finished
}
ENVIRONMENT = {"peer": "DUAL_REVIEW_PEER", "runs": "DUAL_REVIEW_RUNS", "worktrees": "DUAL_REVIEW_WORKTREES"}


def load():
    try:
        given = json.loads(FILE.read_text())
    except FileNotFoundError:
        given = {}
    except ValueError as error:
        sys.exit(f"ERROR: {FILE} is not JSON: {error}")
    may_be_empty = ("peer", "label", "closing")
    if not isinstance(given, dict) or not all(
            key in DEFAULTS and isinstance(value, str) and (value or key in may_be_empty) for key, value in given.items()):
        sys.exit(f"ERROR: {FILE} holds one JSON object of texts. The names are: {', '.join(DEFAULTS)}. Only {', '.join(may_be_empty)} may be empty")
    env = {key: os.environ[name] for key, name in ENVIRONMENT.items() if os.environ.get(name)}
    values = {**DEFAULTS, **given, **env}
    return {**values, **{key: os.path.expanduser(values[key]) for key in ("runs", "worktrees")}}


if __name__ == "__main__":
    print("\n".join(f"{key.upper()}={shlex.quote(value)}" for key, value in load().items()))
