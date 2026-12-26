#!/usr/bin/env python3
"""PreToolUse: block a foreground Bash call that waits by guessing, and name the better way to wait.

Two shapes: a fixed `sleep` of 10 s or more before another command (but not the run time of a program that
the call started in the background and stops right after the sleep), and an `until`/`while` loop that
sleeps and that nothing ends if its condition never comes true. Exit 2 blocks with the reason on
stderr; every other path (bad stdin included) exits 0."""
import json
import os
import re
import sys

THRESHOLD = 10  # seconds; blocking a shorter sleep costs a model call and saves less time than that takes
UNITS = {"": 1, "s": 1, "m": 60, "h": 3600, "d": 86400}
REDIRECTS = r"(?:\s*\d*[<>]+&?\s*[^\s;&|<>]+(?![^\s;&|<>]))*"  # the lookahead keeps `>>>>>>>>` linear
BACKGROUND = REDIRECTS + r"\s*(&(?!&))?"
HEREDOC = re.compile(r"(?<!<)<<-?[ \t]*(['\"]?)([\w-]+)(?![\w-])\1([^\n]*)\n(?:.*?\n)??[ \t]*\2[ \t]*(?=\n|$)", re.S)
LITERAL = re.compile(r"\\.|'[^']*'|\"(?:\\.|[^\"\\])*\"|(?:^|(?<=\s))#[^\n]*", re.S)
# A clock or arithmetic that a test compares keeps its meaning in quotes: `[ "$(date +%s)" -ge "$end" ]`.
CLOCK = re.compile(r"(\[[^\]\n]*?)\"\$(?:SECONDS|\(date [^\"()]*\)|\(\([^\"]*\)\))\"")
DETACHED = re.compile(r"\((?:[^()]|\([^()]*\))*\)" + REDIRECTS + r"\s*&(?!&)")
DO, DONE = r"[;\n]\s*do\b", r"[;&\n]\s*done\b(?!=)"  # `done=1` is a variable
# A loop with no other loop in its body.
LOOP = re.compile(r"(^|[;&|({\n]|\b(?:then|do|else)\s)\s*(for|until|while)\b((?:(?!" + DO + ").)*" + DO +
                  "(?:(?!" + DO + "|" + DONE + ").)*)" + DONE + BACKGROUND, re.S)
# `for i in $(seq 50); do sleep 5; done` looks at nothing in between: it is one sleep. The list ends with its count.
ONLY_SLEEP = re.compile(r"\s+\w+\s+in\b[^;\n]*?\b(\d+)\s*[)}]?\s*" + DO + r"\s+sleep\s+(\d+(?:\.\d+)?)([smhd]?)\s*")
# Arithmetic or a clock in a loop is its limit; `while read` ends with its input.
LIMIT = re.compile(r"\(\(|SECONDS|date (?:-u )?\+%s|^\s*(?:IFS=\S*\s+)?read\b")
# A sleep that feeds a pipe, as in `(cmd; sleep 60) | server`, holds the server's input open.
SLEEP = re.compile(r"(?:^|[;&|{\n])\s*sleep\s+(\d+(?:\.\d+)?)([smhd]?)(?=[\s;&|)]|$)(?!\s*\)?\s*\|(?!\|))" + BACKGROUND)
# `app & p=$!; sleep 12; kill $p` runs a program for a set time. The `&` of `&&`, `|&`, `2>&1` and `&>` starts none.
STARTED = re.compile(r"(?<![&|<>])&(?![&>])")
# Signal 0 and `-l` stop nothing: `kill -0 $p` asks if the program still runs.
STOP = re.compile(r"\s*(?:(?:;|&&)\s*)?kill(?![ \t]+-(?:0|[lL]|[sn][ \t]*0)\b)[ \t]")


def shell_only(cmd):
    """The command without the text this shell does not run or wait for: heredoc bodies, quotes, comments, `(…) &`."""
    text = CLOCK.sub(r"\1$SECONDS", HEREDOC.sub(r"\3", cmd))
    text = LITERAL.sub(lambda m: " " if m[0][0] == "#" or m[0] == "\\\n" else "x", text)
    return DETACHED.sub("x &", re.sub(r"\n\s+", "\n", text))


def blocked_wait(cmd, alone_ok):
    """The wait to block: "loop", the length of a sleep ("60", "2m"), or None."""
    if "sleep" not in cmd:
        return None
    text = shell_only(cmd)
    while m := LOOP.search(text):  # innermost first
        polls = re.search(r"\bsleep\s+[\d$.]", m[3]) and not m[4]
        if polls and m[2] != "for" and not LIMIT.search(m[3]):
            return "loop"
        # The sleep of a loop with a limit is its interval, but a loop around it still sleeps.
        left = " sleep $x" if polls else " x"
        if polls and text[m.end(3)] != "&" and (only := ONLY_SLEEP.fullmatch(m[3])):
            left = f" sleep {int(only[1]) * float(only[2]) * UNITS[only[3]]:.0f}"
        if STARTED.search(m[0], len(m[1])):  # a program that the loop started, or the loop itself, still runs
            left = " x &" + left
        text = text[:m.start()] + m[1] + left + "\n" + text[m.end():]
    started = STARTED.search(text)
    for m in SLEEP.finditer(text):
        if started and started.end() <= m.start(1) and STOP.match(text, m.end()):
            continue
        last = not text[m.end():].strip(" \n;)}")
        if float(m[1]) * UNITS[m[2]] >= THRESHOLD and not m[3] and not (last and alone_ok):
            return m[1] + m[2]
    return None


def reason(ev):
    # hooks.json also names Monitor: Claude Code runs a hook for Bash alone on Monitor calls too, and calls them Bash.
    ti = ev.get("tool_input") or {}
    if ev.get("tool_name") != "Bash" or ti.get("run_in_background"):
        return None
    cmd = ti.get("command") or ""
    # The hook runners of pi and dsh export the session id that they also send.
    pi, dsh = (bool(ev.get("session_id")) and os.environ.get(v) == ev["session_id"]
               for v in ("PI_SESSION_ID", "DSH_SESSION_ID"))
    claude = not pi and not dsh
    wait = blocked_wait(cmd, alone_ok=claude)
    if not wait:
        return None
    # Not `timeout 300 bash -c '…'`: a stock Mac has no `timeout`, and the check would need a second quoting.
    loop = "`for i in $(seq 60); do <check> && break; sleep 5; done`"
    if wait == "loop":
        lines = ["blocked a foreground polling loop without a limit: if its condition never comes true, it never "
                 "ends. Nothing ran.", f"Give it a limit: {loop}."]
    else:
        lines = [f"blocked a foreground `sleep {wait}`: a fixed wait guesses the timing. Nothing ran.",
                 f"Run the check now: often it is ready. If not, wait for it with a limit: {loop}."]
    if dsh:
        lines.insert(1, "Waiting for a subagent? Do not poll: end your turn; dsh delivers \"Background subagent … "
                        "finished\" to you. `job_output` is a tool, not a shell command.")
    if re.search(r"\bgh\s+(?:pr|run|api)\b|\bpr-flow\b", cmd):
        lines.append("For a PR or CI use its own watch: `pr-flow watch`, `gh pr checks <pr> --watch` or "
                     "`gh run watch <id>`; for a review, comment or merge `gh event listen` (recent gh).")
    if claude and not ev.get("agent_id"):  # a foreground subagent loses its background tasks when it ends
        lines.append("Longer than a few minutes: the same with `run_in_background: true`, then end your turn. "
                     "You are told when it ends, as with every background task you started: never poll one.")
    if claude and wait != "loop":
        lines.append("Only when the delay itself is meant (a rate limit, or the user asked for it): a `sleep` as its own "
                     "call is allowed.")
    return "sleep-guard: " + "\n".join(lines)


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
