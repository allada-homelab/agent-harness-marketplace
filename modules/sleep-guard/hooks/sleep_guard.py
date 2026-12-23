#!/usr/bin/env python3
"""PreToolUse: block a Bash call that opens (after any `cd`) with a foreground `sleep N` (N >= 5 s) —
a fixed polling wait that holds the turn and still guesses at timing — and point the
model at a condition wait or the harness's background mechanism. It also blocks a foreground
`until`/`while` loop that sleeps with no `timeout` bounding it. Exit 2 blocks with
the reason on stderr; every other path (including bad stdin) exits 0.
Claude Code blocks this pattern natively; the hook is for pi and dsh."""
import json
import re
import sys

THRESHOLD = 5  # seconds; shorter sleeps are settle delays (a port opening, a file flushing), not polling
# A leading `cd <dir> &&` (or `;`) chain is skipped: agents prefix their polls with it as often as not.
SLEEP = re.compile(r"^\s*(?:cd\s+(?:\"[^\"]*\"|'[^']*'|\S+)\s*(?:&&|;)\s*)*sleep\s+(\d+(?:\.\d+)?)([smhd]?)(?=[\s;&|]|$)")
UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
# An `until`/`while` loop that sleeps waits forever when its condition never comes true (a log that
# ends without the grepped line, a check that stays pending); a `timeout N` anywhere bounds it.
POLL_LOOP = re.compile(r"(?:^|[;&|(\n{]|\b(?:then|do|else)\s)\s*(?:until|while)\s[\s\S]*?\bdo\b[\s\S]*?\bsleep\s+\d")
BOUNDED = re.compile(r"\btimeout\s+(?:-\S+\s+)*\d")


def reason(ev):
    # hooks.json also names Monitor: Claude Code runs a hook for Bash alone on Monitor calls too, and calls them Bash.
    if ev.get("tool_name") != "Bash":
        return None
    ti = ev.get("tool_input") or {}
    if ti.get("run_in_background"):
        return None
    cmd = ti.get("command") or ""
    if POLL_LOOP.search(cmd) and not BOUNDED.search(cmd):
        return ("sleep-guard: blocked a foreground `until`/`while` polling loop with no `timeout`: if its "
                "condition never comes true it holds the turn forever.\n"
                "Bound it and exit on every terminal state: `timeout 300 bash -c 'until <check>; do sleep 5; done'`, "
                "or a fixed count (`for i in $(seq 60); do <check> && break; sleep 5; done`), "
                "or run it in the background.")
    m = SLEEP.match(cmd)
    if not m:
        return None
    rest = ti["command"][m.end():].lstrip()
    if rest.startswith("&") and not rest.startswith("&&"):
        return None  # `sleep N &` is already backgrounded
    secs = float(m.group(1)) * UNITS[m.group(2)]
    if secs < THRESHOLD:
        return None
    return (f"sleep-guard: blocked a foreground `sleep {m.group(1)}{m.group(2)}`.\n"
            "Waiting for a subagent? Do not poll: end your turn; dsh delivers \"Background subagent … finished\" to you.\n"
            "Waiting for a command or CI? Use its own watch (`pr-flow watch`, `gh pr checks --watch`) or "
            "`timeout 300 bash -c 'until <check>; do sleep 5; done'`.\n"
            "On dsh `job_output` is a tool, not a shell command. Fixed delays under 5s are allowed.")


def main():
    try:
        msg = reason(json.load(sys.stdin))
    except Exception:
        return 0  # fail open: a malformed event must never block the shell
    if msg:
        print(msg, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
