#!/usr/bin/env python3
"""Guards a repo's MAIN checkout while it sits on a protected branch.

PreToolUse (Bash): blocks (exit 2) a git command that changes that checkout's branch, files
or history — other sessions and every new worktree read it. Fails open whenever the target
can't be resolved (a `cd $VAR`), since the hint and the skill still cover that case.
In any checkout it also blocks `git worktree add` (worktrees come from `pr-flow start`, which
applies the setup rules) and a stash command that can take another session's entry from the
one stash stack every worktree shares.
PostToolUse (Edit/Write): hints, once per session per repo, after a tracked file is edited
there. PostToolUse (Bash): after any `git push`, says a push is not a result until `pr-flow
watch` returns. Neither ever blocks.

A repo whose convention is to change the protected branch directly opts out with
`git config pr-flow.allowMainCheckout true`. Runs on Claude natively and on pi/dsh through
their hook runners (same stdin shape).
"""
import json
import os
import re
import sys

PROTECTED = {"main", "master", "dev", "develop", "production", "release"}
EDIT_TOOLS = {"Edit", "Write", "NotebookEdit"}
MUTATING = {"commit", "checkout", "switch", "reset", "clean", "rebase", "merge", "cherry-pick", "revert",
            "restore", "am", "pull", "stash"}
# Global flags that take a separate value; -C, -c, --git-dir and --work-tree are walked by name.
GIT_VAL_FLAGS = {"--namespace", "--super-prefix", "--config-env"}
STASH_READ = ("list", "show", "create")
# Words a shell allows before the command it runs, and wrappers that run their arguments as one.
PREFIX_WORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{", "time", "command", "builtin",
                "exec", "nohup"}
# Wrappers with flags of their own, mapped to the flags that take a separate value.
WRAPPER_VAL_FLAGS = {"env": {"-u", "--unset", "-C", "--chdir", "-S", "--split-string"},
                     "timeout": {"-k", "--kill-after", "-s", "--signal"}}
GIT_REPO_ENV = {"GIT_DIR", "GIT_WORK_TREE"}
ENV_ASSIGN = re.compile(r"^[A-Za-z_]\w*=")
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
WORD_SPLIT = re.compile(r"[\s;&|()]+")
HEREDOC_DELIM = re.compile(r"""^\s*(?:'([^']+)'|"([^"]+)"|\\(\S+)|([^\s;&|<>()'"`]+))""")


def git(d, *args):
    import subprocess  # here and in hint(): most Bash calls this hook sees never need them
    return subprocess.run(["git", "-C", d, *args], capture_output=True, text=True, timeout=3)


def protected_main(d):
    """(root, branch) when `d` is in a repo's main checkout on a protected branch, else None."""
    p = git(d, "rev-parse", "--path-format=absolute", "--show-toplevel", "--git-dir", "--git-common-dir",
            "--abbrev-ref", "HEAD")
    if p.returncode:
        return None
    lines = p.stdout.splitlines()
    if len(lines) != 4:
        return None
    top, git_dir, common_dir, branch = lines
    if git_dir != common_dir:
        return None  # linked worktree: a branch here is the agent's own
    # The repo's default branch is protected whatever it is called.
    if branch not in PROTECTED and git(
            d, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").stdout.strip() != f"origin/{branch}":
        return None
    if git(d, "config", "--bool", "pr-flow.allowMainCheckout").stdout.strip() == "true":
        return None
    return top, branch


def resolve(base, path):
    """`path` taken from `base`, or None when the shell would have to expand it."""
    if "$" in path or "`" in path:
        return None
    path = os.path.expanduser(path)
    if not os.path.isabs(path):
        if base is None:
            return None  # an absolute path needs no base, so one unresolved `cd` does not blind the rest
        path = os.path.join(base, path)
    return os.path.realpath(path) if os.path.isdir(path) else None


def _names_shell(line):
    return any(os.path.basename(w) in SHELLS for w in WORD_SPLIT.split(line))


def _strip_heredocs(cmd):
    """Drop heredoc bodies so literal text inside `<<EOF ... EOF` is never parsed as commands.

    A body stays when its opening line names a shell (the body is that shell's script) and
    when its delimiter never comes (it was no heredoc, and dropping the lines would hide them)."""
    out = []
    pending = []  # (strip_tabs, delim, keep) per heredoc still open
    body = []
    in_s = in_d = False  # carried across lines: a quoted string may span them
    arith = 0  # paren depth inside `((...))`, where `<<` is a shift
    for line in cmd.splitlines():
        if pending:
            strip_tabs, delim, keep = pending[0]
            cand = line.lstrip("\t") if strip_tabs else line
            if cand == delim:
                pending.pop(0)
                if keep:
                    out.extend(body)
                body = []
            else:
                body.append(line)
            continue
        out.append(line)
        keep = None
        i = 0
        while i < len(line):
            ch = line[i]
            if in_s:
                if ch == "'":
                    in_s = False
            elif in_d:
                if ch == "\\" and i + 1 < len(line):
                    i += 2
                    continue
                if ch == '"':
                    in_d = False
            else:
                if ch == "\\" and i + 1 < len(line):
                    i += 2
                    continue
                if ch == "'":
                    in_s = True
                elif ch == '"':
                    in_d = True
                elif ch == "#" and (i == 0 or line[i - 1] in (" ", "\t")):
                    break
                elif ch == "(":
                    if arith:
                        arith += 1
                    elif line[i + 1:i + 2] == "(":
                        arith = 2
                        i += 2
                        continue
                elif ch == ")" and arith:
                    arith -= 1
                elif ch == "<" and not arith and i + 1 < len(line) and line[i + 1] == "<":
                    if i + 2 < len(line) and line[i + 2] == "<":
                        i += 3  # here-string <<<, not a heredoc
                        continue
                    j = i + 2
                    strip_tabs = False
                    if j < len(line) and line[j] == "-":
                        strip_tabs = True
                        j += 1
                    m = HEREDOC_DELIM.match(line[j:])
                    if m:
                        delim = next(g for g in m.groups() if g is not None)
                        if keep is None:
                            keep = _names_shell(line)
                        pending.append((strip_tabs, delim, keep))
                        i = j + m.end()
                        continue
            i += 1
    out.extend(body)
    return "\n".join(out)


def _iter_commands(cmd):
    """Split a shell command into simple commands (lists of unquoted tokens) plus subshell markers."""
    s = _strip_heredocs(cmd)
    tokens = []
    cur = []
    in_tok = False
    in_s = in_d = False
    i = 0
    n = len(s)

    def flush_tok():
        nonlocal in_tok
        if in_tok:
            tokens.append("".join(cur))
            cur.clear()
            in_tok = False

    def flush_cmd():
        flush_tok()
        if tokens:
            res = list(tokens)
            tokens.clear()
            return res
        return None

    while i < n:
        ch = s[i]
        if in_s:
            if ch == "'":
                in_s = False
            else:
                cur.append(ch)
            i += 1
            continue
        if in_d:
            if ch == "\\" and i + 1 < n:
                nxt = s[i + 1]
                if nxt == "\n":
                    i += 2
                    continue
                if nxt in ('"', "\\"):
                    cur.append(nxt)
                else:
                    cur.append("\\")
                    cur.append(nxt)
                i += 2
                continue
            if ch == '"':
                in_d = False
            else:
                cur.append(ch)
            i += 1
            continue
        # Unquoted
        if ch == "\\" and i + 1 < n:
            nxt = s[i + 1]
            if nxt != "\n":
                cur.append(nxt)
                in_tok = True
            i += 2
            continue
        if ch == "'":
            in_s = True
            in_tok = True
            i += 1
            continue
        if ch == '"':
            in_d = True
            in_tok = True
            i += 1
            continue
        if ch == "#" and not in_tok:
            while i < n and s[i] != "\n":
                i += 1
            continue
        if ch in (" ", "\t"):
            flush_tok()
            i += 1
            continue
        if ch in (";", "|", "&", "\n"):
            c = flush_cmd()
            if c is not None:
                yield c
            i += 1
            continue
        if ch in ("(", ")"):
            c = flush_cmd()
            if c is not None:
                yield c
            yield (ch,)
            i += 1
            continue
        cur.append(ch)
        in_tok = True
        i += 1

    c = flush_cmd()
    if c is not None:
        yield c


def _wrapper_len(tokens):
    """How many leading tokens are a keyword or wrapper (`then`, `timeout 60`, `env -i`) in front
    of the command that runs; 0 when `tokens` starts with the command itself."""
    name = tokens[0]
    if name in PREFIX_WORDS:
        return 1
    if name not in WRAPPER_VAL_FLAGS:
        return 0
    i = 1
    while i < len(tokens) and tokens[i].startswith("-"):
        i += 2 if tokens[i] in WRAPPER_VAL_FLAGS[name] else 1
    return i + (name == "timeout")  # its duration


def _iter_git_commands(cmd, initial_cwd):
    """Yield `(target_dir, verb, rest_tokens)` for each `git` invocation in `cmd`."""
    current_cwd = initial_cwd
    cwd_stack = []
    for item in _iter_commands(cmd):
        if isinstance(item, tuple):
            if item[0] == "(":
                cwd_stack.append(current_cwd)
            elif item[0] == ")" and cwd_stack:
                current_cwd = cwd_stack.pop()
            continue
        tokens, env_names = item, set()
        while tokens:
            if ENV_ASSIGN.match(tokens[0]):
                env_names.add(tokens[0].split("=", 1)[0])
                skip = 1
            else:
                skip = _wrapper_len(tokens)
            if not skip:
                break
            tokens = tokens[skip:]
        if not tokens:
            continue
        # `GIT_DIR=… git commit` names its repo in the environment: not resolved, so fail open.
        repo_env = bool(env_names & GIT_REPO_ENV)
        if tokens[0] == "popd":
            current_cwd = None
            continue
        if tokens[0] in ("cd", "pushd"):
            args = tokens[1:]
            if args and args[0] == "--":
                args = args[1:]
            if args:
                current_cwd = resolve(current_cwd, args[0])
            continue
        if os.path.basename(tokens[0]) in SHELLS:
            # `bash -c "<script>"`: the script is one token here, so read it as commands too
            j = 1
            has_c = False
            while j < len(tokens) and tokens[j].startswith("-"):
                has_c = has_c or (not tokens[j].startswith("--") and "c" in tokens[j])
                j += 1
            if has_c and j < len(tokens):
                yield from _iter_git_commands(tokens[j], current_cwd)
            continue
        if tokens[0] == "eval":
            yield from _iter_git_commands(" ".join(tokens[1:]), current_cwd)
            continue
        if tokens[0] != "git":
            continue
        target = None if repo_env else current_cwd
        i = 1
        while i < len(tokens) and tokens[i].startswith("-"):
            tok = tokens[i]
            if tok == "--":
                i += 1
                break
            if tok == "-C":
                if i + 1 < len(tokens):
                    target = resolve(target, tokens[i + 1])
                    i += 2
                else:
                    i += 1
            elif tok.startswith("-C") and len(tok) > 2:
                target = resolve(target, tok[2:])
                i += 1
            elif tok.split("=", 1)[0] in ("--work-tree", "--git-dir"):
                # The repo is the work tree it names; a bare --git-dir is not resolved, so fail open.
                val = tok.split("=", 1)[1] if "=" in tok else (tokens[i + 1] if i + 1 < len(tokens) else "")
                target = resolve(target, val) if tok.startswith("--work-tree") else None
                i += 1 if "=" in tok else 2
            elif tok == "-c":
                i += 2
            elif tok.startswith("-c") and len(tok) > 2:
                i += 1
            elif tok in GIT_VAL_FLAGS:
                i += 2
            else:
                i += 1
        if i >= len(tokens):
            continue
        yield target, tokens[i], tokens[i + 1:]


def _stash_allowed(rest):
    """Reading the stack, and applying a named entry; pop/drop/clear/branch or a bare apply
    act on whichever entry is on top, possibly another session's."""
    if not rest:
        return False
    sub = rest[0]
    if sub in STASH_READ:
        return True
    if sub == "apply":
        return any(not t.startswith("-") for t in rest[1:])
    return False


def block(ev):
    if ev.get("tool_name") != "Bash":
        return None
    cmd = (ev.get("tool_input") or {}).get("command") or ""
    initial_cwd = ev.get("cwd") or os.getcwd()
    for target, verb, rest in _iter_git_commands(cmd, initial_cwd):
        if verb == "worktree" and rest and rest[0] == "add":
            return ("pr-flow: make worktrees with `pr-flow start <slug>` (`--base <branch>` for one off "
                    "another branch), not `git worktree add`: start applies the setup rules (no copied "
                    "virtualenvs, .worktreeinclude, a recorded base) that a bare add skips.")
        if verb == "stash" and not _stash_allowed(rest):
            return ("pr-flow: every worktree and session shares one stash stack, so this can take or drop "
                    "another session's entry. Set work aside with a WIP commit (`git add -A && git commit "
                    "-m wip`); `git stash create`/`apply <sha>` do not set the working tree aside.")
        if verb not in MUTATING or (verb in ("pull", "merge") and "--ff-only" in rest):
            continue
        if verb == "stash" and rest and rest[0] in STASH_READ:
            continue
        hit = protected_main(target) if target else None
        if hit:
            root, branch = hit
            return (f"pr-flow: `git {verb}` would change {root}, the main checkout on `{branch}`, which "
                    f"other sessions and every new worktree read. Run `pr-flow start <slug>` (`--carry` "
                    f"moves uncommitted edits along) and do it in the worktree; on main, only `git fetch` "
                    f"and `git pull --ff-only`. If the user wants {branch} changed in place in this repo, "
                    f"they opt it out with `git -C {root} config pr-flow.allowMainCheckout true`.")
    return None


def push_hint(ev):
    cmd = (ev.get("tool_input") or {}).get("command") or ""
    initial_cwd = ev.get("cwd") or os.getcwd()
    if not any(verb == "push" for _, verb, _ in _iter_git_commands(cmd, initial_cwd)):
        return None
    return ("pr-flow: a push is not a result. If it updated a PR, run `pr-flow -C <worktree> watch` before "
            "reporting it: watch waits until the PR head is the commit you pushed (a GitHub error can drop a "
            "push) and returns CI's verdict on it.")


def hint(ev):
    if ev.get("tool_name") == "Bash":
        return push_hint(ev)
    if ev.get("tool_name") not in EDIT_TOOLS:
        return None
    ti = ev.get("tool_input") or {}
    fp = ti.get("file_path") or ti.get("notebook_path")
    if not fp:
        return None
    base = ev.get("cwd") or os.getcwd()
    fp = os.path.abspath(os.path.join(base, fp))
    d = os.path.dirname(fp)
    hit = protected_main(d)
    if not hit:
        return None
    root, branch = hit
    if git(d, "ls-files", "--error-unmatch", "--", fp).returncode:
        return None  # untracked: .env, overlays, scratch
    import hashlib
    import tempfile
    sid = str(ev.get("session_id") or os.getppid())
    sid_hash = hashlib.sha256(sid.encode()).hexdigest()[:16]
    # Own 0700 dir per user: in shared /tmp another local user could pre-create the marker
    # and silence the hint. os.open below still refuses a pre-existing file or symlink.
    mdir = os.path.join(tempfile.gettempdir(), f"pr-flow-hint-{os.getuid()}")
    os.makedirs(mdir, mode=0o700, exist_ok=True)
    if os.stat(mdir).st_uid != os.getuid() or (os.stat(mdir).st_mode & 0o077):
        return None
    marker = os.path.join(mdir, f"{sid_hash}.{hashlib.sha1(root.encode()).hexdigest()[:12]}")
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    except FileExistsError:
        return None
    return (f"pr-flow: you just changed a tracked file while {root} is on `{branch}` in its main "
            f"checkout. Unless the user said to work on {branch} directly, run "
            f"`pr-flow start <slug> --carry` now — it moves these uncommitted edits into a "
            f"worktree — and continue there.")


def main():
    try:
        ev = json.load(sys.stdin)
        if ev.get("hook_event_name") == "PreToolUse":
            reason = block(ev)
            if reason:
                print(reason, file=sys.stderr)
                return 2
            return 0
        text = hint(ev)
    except Exception:  # fail open: a guard that wedges the tool loop is worse than what it guards
        return 0
    if text:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
