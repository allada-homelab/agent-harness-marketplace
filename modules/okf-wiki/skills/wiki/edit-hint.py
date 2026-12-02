#!/usr/bin/env python3
"""PreToolUse hook (Edit/Write): the first touch of a path in a session surfaces the .wiki/
concepts that name that repo-relative path, so a known gotcha is read before the edit.

Standalone, not an okf.py verb: it runs on every Edit and Write, and importing okf.py costs
about 80 ms per call. Stdlib only, no git; silent without a .wiki/, a session id or a match."""
import hashlib
import json
import os
import re
import sys


def main() -> None:
    ev = json.load(sys.stdin)
    path = (ev.get("tool_input") or {}).get("file_path")
    sid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(ev.get("session_id") or ""))
    if not (path and sid):
        return
    root = os.path.realpath(ev.get("cwd") or os.getcwd())
    while not os.path.isdir(os.path.join(root, ".wiki")):
        parent = os.path.dirname(root)
        if parent == root:
            return
        root = parent
    rel = os.path.relpath(os.path.realpath(path), root)
    if rel.startswith("..") or rel.startswith(".wiki" + os.sep):
        return
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    state = os.path.join(base, "okf-wiki", hashlib.sha1(root.encode()).hexdigest()[:12],
                         f"session-{sid}.hints.json")  # session-*.json: okf.py's TTL sweep prunes it
    try:
        with open(state) as f:
            seen = json.load(f)
    except (OSError, ValueError):
        seen = []
    if rel in seen:
        return
    os.makedirs(os.path.dirname(state), exist_ok=True)
    with open(state, "w") as f:
        json.dump([*seen, rel], f)
    pat = re.compile(r"(?<![\w/.-])" + re.escape(rel) + r"(?![\w])")
    wiki, hits = os.path.join(root, ".wiki"), []
    for dirpath, dirs, files in os.walk(wiki):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in sorted(files):
            if not name.endswith(".md") or name in ("index.md", "log.md"):
                continue
            p = os.path.join(dirpath, name)
            with open(p, encoding="utf-8") as f:
                text = f.read()
            front = text.split("\n---", 1)[0] if text.startswith("---\n") else None
            if front is None or not pat.search(text) or re.search(r"^status:\s*deprecated", front, re.M):
                continue
            m = re.search(r"^description:\s*(.*)$", front, re.M)
            desc = m.group(1).strip().strip("\"'") if m else ""
            hits.append(f"- {os.path.relpath(p, wiki)[:-3]}: {desc}")
    if hits:
        text = f"okf-wiki: .wiki/ concepts that name {rel}; read them before editing it:\n" + "\n".join(hits[:5])
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": text}}))


try:
    main()
except Exception as e:  # a hook must never wedge the session: fail open, loudly
    print(f"okf-wiki: edit-hint failed: {e}", file=sys.stderr)
