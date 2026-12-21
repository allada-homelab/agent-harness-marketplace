#!/usr/bin/env python3
"""PreToolUse hook (Bash and the file tools): a call that matches a concept's `triggers`
surfaces that concept's id and description, once per session (per subagent), so the runbook
step or known failure is in front of the agent at the command it matters to.

Standalone, not an okf.py verb: it runs on every Bash, Read, Edit and Write call. Each call
stats .wiki/ and reads a cached trigger table from the okf-wiki state dir; only when a concept
file changed does it import okf.py (about 80 ms) to rebuild the table. Stdlib only, no git, no
network; it informs and never blocks, and any error leaves it silent."""
import json
import os
import re
import sys

FILE_TOOLS = ("Read", "Edit", "Write", "MultiEdit")
MAX_HITS = 5


def bundle_stamp(wiki: str) -> str:
    """Changes whenever a concept file is added, removed or rewritten."""
    import hashlib
    parts = []
    for dirpath, dirs, files in os.walk(wiki):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            if name.endswith(".md"):
                st = os.stat(os.path.join(dirpath, name))
                parts.append(f"{os.path.join(dirpath, name)}\0{st.st_mtime_ns}\0{st.st_size}")
    return hashlib.sha1("\n".join(sorted(parts)).encode()).hexdigest()


def table(root: str, state: str) -> list[dict]:
    wiki = os.path.join(root, ".wiki")
    stamp, cache = bundle_stamp(wiki), os.path.join(state, "triggers.json")
    try:
        with open(cache) as f:
            st = json.load(f)
        if st["stamp"] == stamp:
            return st["concepts"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from pathlib import Path

    import okf
    concepts = okf.trigger_table(okf.load(Path(wiki)))
    okf._save_state(Path(cache), {"stamp": stamp, "concepts": concepts})
    return concepts


def word(c: str) -> bool:
    return c.isalnum() or c == "_"


def has_words(text: str, t: str) -> bool:
    """`t` occurs in `text` with no word character either side: `lmcache` matches
    `stop lmcache-server`, not `mylmcache`. Plain find, no regex: one compile per trigger
    would cost more than the rest of the call."""
    i = text.find(t)
    while i >= 0:
        j = i + len(t)
        if (i == 0 or not word(text[i - 1])) and (j == len(text) or not word(text[j])):
            return True
        i = text.find(t, i + 1)
    return False


def matches(c: dict, tool: str, arg: str) -> bool:
    if tool == "Bash":
        return any(has_words(arg, t) for t in c["commands"])
    import fnmatch
    # A glob whose literal prefix the path lacks cannot match: skip compiling it.
    return any(arg.startswith(re.split(r"[*?[]", g, maxsplit=1)[0]) and fnmatch.fnmatchcase(arg, g)
               for g in c["paths"])


def main() -> None:
    ev = json.load(sys.stdin)
    tool, ti = ev.get("tool_name"), ev.get("tool_input") or {}
    arg = ti.get("command") if tool == "Bash" else ti.get("file_path") if tool in FILE_TOOLS else None
    if not (arg and ev.get("session_id")):
        return
    root = os.path.realpath(ev.get("cwd") or os.getcwd())
    while not os.path.isdir(os.path.join(root, ".wiki")):
        parent = os.path.dirname(root)
        if parent == root:
            return
        root = parent
    if tool != "Bash":
        arg = os.path.relpath(os.path.realpath(arg), root)
        if arg.startswith("..") or arg.startswith(".wiki" + os.sep):
            return
    import hashlib  # after the early exits: most repos have no .wiki/ and never need it

    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    state = os.path.join(base, "okf-wiki", hashlib.sha1(root.encode()).hexdigest()[:12])
    hits = [c for c in table(root, state) if matches(c, tool, arg)]
    if not hits:
        return
    sid = re.sub(r"[^A-Za-z0-9_.-]", "_", "-".join(str(ev[k]) for k in ("session_id", "agent_id") if ev.get(k)))
    seen_file = os.path.join(state, f"session-{sid}.triggers.json")  # session-*.json: okf.py's TTL sweep prunes it
    try:
        with open(seen_file) as f:
            seen = json.load(f)
    except (OSError, ValueError):
        seen = []
    hits = [c for c in hits if c["id"] not in seen][:MAX_HITS]
    if not hits:
        return
    with open(seen_file, "w") as f:
        json.dump([*seen, *(c["id"] for c in hits)], f)
    what = "this command" if tool == "Bash" else arg
    lines = [f"- [{c['type']}] {c['id']}: {c['description']} (.wiki/{c['id']}.md)" for c in hits]
    text = (f"okf-wiki: {what} matches the triggers of these .wiki/ concepts, recorded for exactly "
            f"this step; read each before the next step:\n" + "\n".join(lines))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}}))


try:
    main()
except Exception:  # runs on every tool call: fail open and silent, never wedge or spam the session
    pass
