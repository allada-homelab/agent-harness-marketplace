#!/usr/bin/env python3
"""Guards a repo's MAIN checkout while it sits on a protected branch.

PreToolUse (Bash): blocks (exit 2) a git command that changes that checkout's branch, files
or history — other sessions and every new worktree read it. Fails open whenever the target
can't be resolved (a `cd $VAR`), since the hint and the skill still cover that case.
In any checkout it also blocks `git worktree add` (worktrees come from `pr-flow start`, which
applies the setup rules; without an `origin` it can make none, so there the command passes) and a stash command that can take another session's entry from the
one stash stack every worktree shares.
PostToolUse (Edit/Write): hints, once per session per repo, after a tracked file is edited
there. PostToolUse (Bash): after any `git push`, says a push is not a result until `pr-flow
watch` returns; after a `pr-flow start` in a repo the session did not begin in, names that
repo's agent files. Neither ever blocks.

A repo whose convention is to change the protected branch directly opts out with
`git config pr-flow.allowMainCheckout true`, which only the user may set: an agent's own is blocked. In a repo without an `origin` remote
that guard and both hints are off: pr-flow works only with `origin`. Runs on Claude natively and on pi through
its hook runner (same stdin shape).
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
OPT_OUT = "pr-flow.allowmaincheckout"  # git config keys ignore case here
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
STARTED = re.compile(r"^pr-flow: start ok (.+)$", re.M)
WORD_SPLIT = re.compile(r"[\s;&|()]+")
HEREDOC_DELIM = re.compile(r"""^\s*(?:'([^']+)'|"([^"]+)"|\\(\S+)|([^\s;&|<>()'"`]+))""")


def git(d, *args):
    import subprocess  # here and in hint(): most Bash calls this hook sees never need them
    return subprocess.run(["git", "-C", d, *args], capture_output=True, text=True, timeout=3)


def no_origin(d):
    """True when `d` is in a repo without an `origin` remote; False when it has one or git cannot say."""
    try:
        p = git(d, "remote")
    except Exception:  # a timeout must not switch the guard off
        return False
    return p.returncode == 0 and "origin" not in p.stdout.split()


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
    if git(d, "config", "--bool", "pr-flow.allowMainCheckout").stdout.strip() == "true" or no_origin(d):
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


def _find(s, sub, i):
    """Index of the next `sub` at or after `i`, or the end of `s`."""
    j = s.find(sub, i)
    return len(s) if j < 0 else j


def _heredoc_bodies(s, i, pending):
    """Skip the bodies of the heredocs opened on the line ending at `i`: (index after them, the
    bodies to read as commands). One whose delimiter never comes was no heredoc, so the text
    from there on stays in place."""
    kept = []
    for strip_tabs, delim, keep in pending:
        m = re.compile("^" + ("\t*" if strip_tabs else "") + re.escape(delim) + "$", re.M).search(s, i)
        if not m:
            break
        if keep:
            kept.append(s[i:m.start()])
        i = min(m.end() + 1, len(s))
    pending.clear()
    return i, kept


def _lex(s, i=0, closer=None, pending=None):
    """Yield the simple commands in `s[i:]` (lists of unquoted tokens) and a `("(",)` / `(")",)`
    marker around each subshell and command substitution, up to an unquoted `closer`; return the
    index after it.

    One pass holds every quoting context: a command substitution starts a fresh one even inside
    double quotes, and a heredoc body is skipped where it sits, so a quote character in either
    never changes how the rest of the command reads. A body stays when its opening line names a
    shell (it is that shell's script)."""
    pending = [] if pending is None else pending  # (strip_tabs, delim, keep) per heredoc still open
    tokens, cur = [], []
    in_tok = in_d = False
    depth = arith = 0  # open parens in this frame; how many of them are inside `((...))`
    n = len(s)

    def end_tok():
        nonlocal in_tok
        if in_tok:
            tokens.append("".join(cur))
            cur.clear()
            in_tok = False

    def end_cmd():
        end_tok()
        done = list(tokens)
        tokens.clear()
        return [done] if done else []

    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n:
            nxt = s[i + 1]
            if nxt != "\n":
                cur.append(ch + nxt if in_d and nxt not in '"\\' else nxt)
                in_tok = True
            i += 2
        elif ch == closer and not in_d and not depth:
            yield from end_cmd()
            return i + 1
        elif ch == '"':
            in_d = not in_d
            in_tok = True
            i += 1
        elif ch == "`" or (ch == "$" and s[i + 1:i + 2] == "(" and s[i + 2:i + 3] != "("):
            # The substitution's commands run where this one does; the token only records that it
            # holds something the shell expands, so a path built from it is never resolved.
            cur.append("$()")
            in_tok = True
            yield ("(",)
            i = yield from _lex(s, i + 1 + (ch == "$"), "`" if ch == "`" else ")", pending)
            yield (")",)
        elif in_d:
            cur.append(ch)
            i += 1
        elif ch == "'":
            j = _find(s, "'", i + 1)
            cur.append(s[i + 1:j])
            in_tok = True
            i = j + 1
        elif ch == "#" and not in_tok:
            i = _find(s, "\n", i)
        elif ch in " \t":
            end_tok()
            i += 1
        elif ch == "\n":
            yield from end_cmd()
            i += 1
            if pending:
                i, kept = _heredoc_bodies(s, i, pending)
                for body in kept:
                    yield from _lex(body)
        elif ch in ";|&":
            yield from end_cmd()
            i += 1
        elif ch == "(":
            yield from end_cmd()
            yield ("(",)
            depth += 1
            if arith or s[i + 1:i + 2] == "(":
                arith += 1
            i += 1
        elif ch == ")":
            yield from end_cmd()
            yield (")",)
            depth = max(depth - 1, 0)
            arith = max(arith - 1, 0)
            i += 1
        elif ch == "<" and s[i + 1:i + 2] == "<" and not arith:
            here_string = s[i + 2:i + 3] == "<"  # `<<<` opens no heredoc
            if not here_string:
                eol = _find(s, "\n", i)
                strip_tabs = s[i + 2:i + 3] == "-"
                m = HEREDOC_DELIM.match(s[i + 2 + strip_tabs:eol])
                if m:
                    opening = s[s.rfind("\n", 0, i) + 1:eol]
                    pending.append((strip_tabs, m.group(m.lastindex), _names_shell(opening)))
            cur.append("<<<" if here_string else "<<")
            in_tok = True
            i += 2 + here_string
        else:
            cur.append(ch)
            in_tok = True
            i += 1
    yield from end_cmd()
    return n


def _wrapper_len(tokens):
    """How many leading tokens are a keyword or wrapper (`then`, `timeout 60`, `env -i`) in front
    of the command that runs; 0 when `tokens` starts with the command itself."""
    name = os.path.basename(tokens[0])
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
    for item in _lex(cmd):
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
        if os.path.basename(tokens[0]) != "git":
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


def _opts_out(rest):
    """True for a `git config` that switches the guard off; reading, unsetting or `false` is fine."""
    words = [t.lower() for t in rest if not t.startswith("-")]
    if words[:1] == ["get"] or any(t.startswith(("--get", "--unset")) for t in rest) or OPT_OUT not in words:
        return False
    value = words[words.index(OPT_OUT) + 1:]
    # `2>/dev/null` is a word here too
    return bool(value) and not re.match(r"\d*[<>]", value[0]) and value[0] not in ("", "false", "no", "off", "0")


def block(ev):
    if ev.get("tool_name") != "Bash":
        return None
    cmd = (ev.get("tool_input") or {}).get("command") or ""
    initial_cwd = ev.get("cwd") or os.getcwd()
    for target, verb, rest in _iter_git_commands(cmd, initial_cwd):
        if verb == "worktree" and rest and rest[0] == "add" and not (target and no_origin(target)):
            return ("pr-flow: make worktrees with `pr-flow start <slug>` (`--base <branch>` for one off "
                    "another branch), not `git worktree add`: start applies the setup rules (no copied "
                    "virtualenvs, .worktreeinclude, a recorded base) that a bare add skips.")
        if verb == "config" and _opts_out(rest):
            return ("pr-flow: only the user switches this guard off. Work in a worktree (`pr-flow start "
                    "<slug>`), or ask the user to run this command themselves and say why.")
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
                    f"they opt it out themselves with `git -C {root} config pr-flow.allowMainCheckout true`.")
    return None


def push_hint(ev):
    cmd = (ev.get("tool_input") or {}).get("command") or ""
    initial_cwd = ev.get("cwd") or os.getcwd()
    if not any(verb == "push" and not (target and no_origin(target))
               for target, verb, _ in _iter_git_commands(cmd, initial_cwd)):
        return None
    return ("pr-flow: a push is not a result. If it updated a PR, run `pr-flow -C <worktree> watch` before "
            "reporting it: watch waits until the PR head is the commit you pushed (a GitHub error can drop a "
            "push) and returns CI's verdict on it.")


def start_hint(ev):
    """A harness loads agent files only for the directory its session began in, so work that moves
    to another repo has not seen the ones there."""
    home = os.environ.get("CLAUDE_PROJECT_DIR")
    said = ev.get("tool_response") or ""
    if isinstance(said, dict):  # Claude's own shape; pi's runner sends the text
        said = said.get("stdout") or ""
    m = STARTED.search(said)
    if not home or not m or "pr-flow" not in (ev.get("tool_input") or {}).get("command", ""):
        return None
    wt = m[1]
    here, there = (git(d, "rev-parse", "--path-format=absolute", "--git-common-dir").stdout for d in (home, wt))
    if here == there:
        return None
    # One of the two: AGENTS.md is often a symlink to CLAUDE.md.
    steps = [f"read {wt}/{f}" for f in ("CLAUDE.md", "AGENTS.md") if os.path.isfile(f"{wt}/{f}")][:1]
    if os.path.isfile(f"{wt}/.wiki/index.md"):
        steps.append(f"grep {wt}/.wiki/index.md for the task's terms")
    if not steps:
        return None
    return (f"pr-flow: this session began outside this repo, so its agent files are not loaded: "
            f"{' and '.join(steps)} before editing.")


def hint(ev):
    if ev.get("tool_name") == "Bash":
        return "\n".join(filter(None, (push_hint(ev), start_hint(ev)))) or None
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
