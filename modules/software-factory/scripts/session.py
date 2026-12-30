"""What kind of Claude Code session this program runs in. hooks/last-prompt imports this at every prompt, so it stays
small."""
import os
from pathlib import Path


def kind():
    """"terminal", "app" (`claude remote-control` serves it to the Claude app), "background", "script" for a `claude -p`,
    or None where that can't be told. The user types into all but a script."""
    attended, background = os.environ.get("CLAUDE_CODE_SESSION_ATTENDED"), "CLAUDE_JOB_DIR" in os.environ
    if attended == "1":
        return "background" if background else "terminal"
    if attended != "0":   # the docs don't name this variable
        return None
    # An app session has some CLAUDE_CODE_BRIDGE_…. The docs name only one of those, CLAUDE_CODE_BRIDGE_SESSION_ID, and
    # just that one is missing there.
    if not background and not any(name.startswith("CLAUDE_CODE_BRIDGE_") for name in os.environ):
        return "script"
    # A script inherits all of these from the session that runs it. But then a command of that session started its
    # Claude Code, and each command gets CLAUDE_CODE_CHILD_SESSION. Only Linux shows what a program was started with.
    try:
        born = Path("/proc", os.environ["CLAUDE_PID"], "environ").read_bytes()
    except (KeyError, OSError):
        return None
    if b"CLAUDE_CODE_CHILD_SESSION=1" in born.split(b"\0"):
        return "script"
    return "background" if background else "app"
