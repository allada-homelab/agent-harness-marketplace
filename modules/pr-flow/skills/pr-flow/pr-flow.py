#!/usr/bin/env python3
"""pr-flow — branch + worktree → PR → watch until green → (merge when told) → teardown.

Stdlib only. `gh` and `git` are shelled out; PR_FLOW_GH / PR_FLOW_GIT override the
binaries so tests replay recorded answers. Final stdout line is a stable interface:
    pr-flow: <verb> <verdict> [<url-or-path>]
"""
import argparse
import contextlib
import fcntl
import functools
import glob
import hashlib
import json
import os
import re
import secrets
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

GH = os.environ.get("PR_FLOW_GH", "gh")
GIT = os.environ.get("PR_FLOW_GIT", "git")
DEVC = os.environ.get("PR_FLOW_DEVC", "devc")
DOCKER = os.environ.get("PR_FLOW_DOCKER", "docker")
DEVC_DOWN_TIMEOUT = float(os.environ.get("PR_FLOW_DEVC_TIMEOUT", "300"))
BRANCH_PREFIXES = {"feat", "fix", "docs", "chore", "refactor", "test", "perf", "ci", "build"}
PROTECTED = {"main", "master", "dev", "develop", "production", "release"}
EXIT = {"ok": 0, "green": 0, "merged": 0, "checks-failed": 10, "conflict": 11, "review": 12,
        "closed": 13, "timeout": 14, "attempts-exhausted": 15, "ci-green-awaiting-review": 16,
        "other-base": 17, "not-landed": 18, "brings-others": 19}
MAX_ATTEMPTS = 5
FIX_CLASS = {"checks-failed", "conflict", "review"}


class Fail(Exception):
    """A refusal or a failed prerequisite. Message goes to stderr, exit 2."""


class _Retry(Exception):
    """Internal: a transient gh failure (classify()'s unresolved() callback, a merge-queue read).
    The caller's loop treats it as 'read again' rather than a terminal verdict."""


class _Gone(Exception):
    """The directory a command was to run in no longer exists: a worktree removed mid-run."""


def sh(*args, cwd=None, check=True, timeout=600, input=None, errors=None, env=None):
    try:
        p = subprocess.run([str(a) for a in args], cwd=cwd, text=True, capture_output=True, timeout=timeout,
                           input=input, errors=errors, env=env)
    except FileNotFoundError as e:
        if cwd is None or str(e.filename) != str(cwd):
            raise  # the program itself is missing
        raise _Gone(cwd) from e
    if check and p.returncode:
        raise Fail(f"{' '.join(map(str, args))} failed (rc {p.returncode}): {p.stderr.strip() or p.stdout.strip()}")
    return p.stdout.rstrip("\r\n")


def git(*args, cwd=None, **kw):
    return sh(GIT, *args, cwd=cwd, **kw)


def gh(*args, cwd=None, **kw):
    return sh(GH, *args, cwd=cwd, **kw)


def fetch_tracking(branch, cwd, **kw):
    # Explicit refspec: in a single-branch clone `git fetch origin <branch>` writes only
    # FETCH_HEAD, leaving refs/remotes/origin/<branch> missing or stale.
    git("fetch", "-q", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}", cwd=cwd, **kw)


def warn(msg):
    print(f"pr-flow: {msg}", file=sys.stderr)


def done(verb, verdict, extra=""):
    print(f"pr-flow: {verb} {verdict}{(' ' + str(extra)) if extra else ''}")
    return EXIT.get(verdict, 0)


@dataclass
class Ctx:
    main_root: Path
    common_dir: Path
    is_main: bool
    branch: str


def repo_ctx(cwd):
    try:
        out = git("rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir", "--abbrev-ref", "HEAD",
                  cwd=cwd).splitlines()
    except Fail as e:
        raise Fail(wrong_side(cwd) or f"{e}\n{cwd} is not in a git checkout; run pr-flow from the repo, or pass "
                   "-C <repo or worktree path> (e.g. pr-flow -C <worktree> watch)")
    git_dir, common, branch = Path(out[0]), Path(out[1]), out[2]
    return Ctx(main_root=common.parent, common_dir=common, is_main=(git_dir == common), branch=branch)


def default_base(root):
    try:
        ref = git("symbolic-ref", "--short", "refs/remotes/origin/HEAD", cwd=root)
        return ref.split("/", 1)[1]
    except Fail:
        return "main"


def protected(root, branch):
    """A well-known long-lived branch name, or whatever this repo calls its default branch."""
    return branch in PROTECTED or branch == default_base(root)


def branch_base(root, branch):
    """The base branch recorded for `branch` by `start`, falling back to the repo default."""
    try:
        return git("config", f"branch.{branch}.pr-flow-base", cwd=root)
    except Fail:
        return default_base(root)


def worktrees(root):
    """[(path, branch)] from `git worktree list --porcelain`, main checkout included."""
    out, path, branch = [], None, None
    for line in git("worktree", "list", "--porcelain", cwd=root).splitlines() + [""]:
        if line.startswith("worktree "):
            path = Path(line[9:])
        elif line.startswith("branch "):
            branch = line[7:].replace("refs/heads/", "", 1)
        elif line == "":
            if path is not None:
                out.append((path, branch))
            path, branch = None, None
    return out


def has_branch(root, branch):
    return commit_of(root, f"refs/heads/{branch}") is not None


def worktree_commands(root, verb):
    """`pr-flow -C <worktree> <verb>` for each worktree with a folder here, so a refusal on main names the exact command."""
    trees = [(p, b) for p, b in worktrees(root) if b and p.resolve() != root.resolve()]
    lines = [f"pr-flow -C {p} {verb}" for p, _ in trees if os.path.isdir(p)]
    if away := [b for p, b in trees if other_side(root, b, p)]:
        lines.append(f"(out of reach here, on the other side of a dev container or not readable: {', '.join(away)})")
    return "\n".join(lines) or "(no worktree yet: pr-flow start <slug>)"


def teardown_command(ctx, branch):
    """What a shell sitting inside the worktree runs instead, so it never ends in a deleted directory."""
    return f"cd {ctx.main_root} && pr-flow teardown {branch}"


def worktree_for_branch(root, branch):
    for path, b in worktrees(root):
        if b == branch and path.resolve() != root.resolve():
            return path
    return None


RUN_IN = Path()   # the folder this run is about, -C included; `main` sets it, since the commands change theirs


def git_file(records, here):
    """(the record that `here`/.git names, a path of the side that made the worktree; the .git that the clone's record of that
    name lists)."""
    named = here / (here / ".git").read_text().strip().removeprefix("gitdir: ")   # <the clone there>/.git/worktrees/<id>
    record = records / named.name
    return named, record / (record / "gitdir").read_text().strip()


def other_side(root, branch, wt):
    """What to say when `wt`, where git lists the worktree of `branch`, is not here, but its folder is, or may be; else None.
    A dev container and its host have the clone at different paths, and git keeps the path of the side that made the worktree:
    on the other side a worktree in use looks deleted."""
    if os.path.isdir(wt):
        return None
    records, unknown = repo_ctx(root).common_dir / "worktrees", None
    mine = RUN_IN, *RUN_IN.parents   # a container can have one worktree and the clone's .git, and nothing else of the clone
    for here in (wt, *(root.joinpath(*wt.parts[i:]) for i in range(1, len(wt.parts))), *mine):
        try:
            named, listed = git_file(records, here)
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            continue
        except OSError as e:
            unknown = e
            continue
        if listed == wt / ".git":   # else the folder is another worktree's by now
            said = (f"{branch} is checked out in {here}, but git lists that worktree as {wt}, its path on the other side of a dev "
                    "container (inside it, or on its host). Run this command there")
            if here in mine and os.path.exists(named):   # both sides use this .git: after a repair here, it would look deleted there
                return f"{said}, where git's record is right. If the folder was only moved by hand, move it back first"
            return (f"{said}. If that side is gone for good, or this clone was moved: look at what the folder holds, then "
                    f"git -C {root} worktree repair {here}, and run this again here")
        if here in mine and not os.path.exists(listed):
            unknown = f"this side has {here}, but not the clone's own folders"
    return unknown and (f"cannot tell whether the worktree of {branch}, {wt}, was deleted, so it is left alone ({unknown}). "
                        f"Look on the side that made it; only if it was deleted: git -C {root} worktree remove {wt}")


def wrong_side(cwd):
    """What `other_side` says of the worktree that `cwd` is in, when git works in the clone around it but not in it; else None."""
    with contextlib.suppress(Fail, OSError, StopIteration):
        here = next(d for d in (cwd, *cwd.parents) if (d / ".git").is_file())
        ctx = repo_ctx(here.parent)
        wt = git_file(ctx.common_dir / "worktrees", here)[1].parent
        return other_side(ctx.main_root, next(b for p, b in worktrees(ctx.main_root) if p == wt) or "a detached HEAD", wt)


def ensure_excludes(root):
    """Keep .claude/worktrees/ and .agents/worktrees out of `git status` for this repo.

    Without this, pr-flow's own scaffolding (and every worktree nested under it) reads
    as untracked content, so a clean repo looks dirty and start's carry-over stash would
    scoop up the scaffolding itself instead of leaving root exactly as it was.
    """
    exclude = root / ".git" / "info" / "exclude"
    wanted = ["/.claude/worktrees/", "/.agents/worktrees"]
    text = exclude.read_text() if exclude.exists() else ""
    lines = text.splitlines()
    missing = [w for w in wanted if w not in lines]
    if missing:
        exclude.parent.mkdir(parents=True, exist_ok=True)
        with exclude.open("a") as f:
            if text and not text.endswith("\n"):
                f.write("\n")
            for w in missing:
                f.write(w + "\n")


def ensure_worktree_dirs(root):
    ensure_excludes(root)
    real = root / ".claude" / "worktrees"
    real.mkdir(parents=True, exist_ok=True)
    agents = root / ".agents"
    agents.mkdir(exist_ok=True)
    link = agents / "worktrees"
    target = "../.claude/worktrees"
    if link.is_symlink():
        if os.readlink(link) != target:
            link.unlink()
            link.symlink_to(target)
    elif link.exists():
        raise Fail(f"{link} is a real directory, not a symlink to {target}; move it aside and rerun")
    else:
        link.symlink_to(target)
    return real


WORKTREES_REL = Path(".claude") / "worktrees"
# Finder litters every directory it opens with .DS_Store; it is never work, so it never makes a
# checkout dirty (nor gets carried by start).
NOT_WORK = ":(exclude,glob)**/.DS_Store"


def worktreeinclude_matches(root):
    """Resolve .worktreeinclude patterns to repo-relative paths.

    Refuses (Fail) any pattern that is absolute, `~`-rooted, or whose glob match resolves
    outside the repo (e.g. `../secret`) — such a pattern would read or write outside both
    the main checkout and the worktree it's meant to seed. Also refuses a match that is, holds
    or sits inside a virtualenv (a `pyvenv.cfg`): its scripts' shebangs and editable `.pth`
    entries are absolute paths into the main checkout, so the worktree would silently run
    and import main's code.
    """
    inc = root / ".worktreeinclude"
    if not inc.is_file():
        return []
    root_r = root.resolve()
    matches = []
    for pattern in inc.read_text().splitlines():
        pattern = pattern.strip()
        if not pattern or pattern.startswith("#"):
            continue
        if os.path.isabs(pattern) or pattern.startswith("~"):
            raise Fail(f".worktreeinclude: {pattern!r} must be a repo-relative pattern")
        for src in glob.glob(str(root_r / pattern), recursive=True):
            src_path = Path(src)
            resolved = src_path.resolve()
            try:
                resolved_rel = resolved.relative_to(root_r)
            except ValueError:
                raise Fail(f".worktreeinclude: {pattern!r} resolves outside the repo ({resolved})")
            try:
                rel = Path(os.path.normpath(src)).relative_to(root_r)
            except ValueError:
                raise Fail(f".worktreeinclude: {pattern!r} resolves outside the repo ({src_path})")
            if rel.parts and (rel.parts[0] == ".git" or rel.is_relative_to(WORKTREES_REL)):
                continue
            ancestors = ([root_r / Path(*rel.parts[:i]) for i in range(1, len(rel.parts) + 1)]
                         + [root_r / Path(*resolved_rel.parts[:i]) for i in range(1, len(resolved_rel.parts) + 1)])
            # A worktree's own virtualenv is not copied (copy_worktreeinclude skips that tree).
            if any((a / "pyvenv.cfg").is_file() for a in ancestors) or (resolved.is_dir() and any(
                    not v.is_relative_to(root_r / WORKTREES_REL) for v in resolved.rglob("pyvenv.cfg"))):
                raise Fail(f".worktreeinclude: {pattern!r} copies a virtualenv ({rel}); its absolute paths "
                           "point into the main checkout. Drop it and let the worktree build its own "
                           "(uv builds one on first `uv run`).")
            if rel not in matches:
                matches.append(rel)
    return matches


def copy_worktreeinclude(root, wt, rel_paths):
    # A match that holds .claude/worktrees (`.claude`, `.claude/**`) would copy every worktree,
    # the new one included, into the new one.
    skip = root / WORKTREES_REL

    def ignore(d, names):
        return [n for n in names if Path(d) / n == skip]

    for rel in rel_paths:
        src, dst = root / rel, wt / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True, symlinks=True, ignore=ignore)
        else:
            shutil.copy2(src, dst)


def _stash_entry(root, tag):
    """(sha, stash@{n}) of the entry whose message ends with `tag`, or None."""
    for line in git("stash", "list", "--format=%H %gd %gs", cwd=root).splitlines():
        sha, ref, subject = line.split(" ", 2)
        if subject.endswith(tag):
            return sha, ref
    return None


def stash_sha(root, tag):
    entry = _stash_entry(root, tag)
    return entry and entry[0]


def drop_stash(root, tag):
    entry = _stash_entry(root, tag)
    if entry:
        git("stash", "drop", "-q", entry[1], cwd=root)


def _resolve_carry_path(p, cwd, root_r):
    """`p` as a repo-relative path, read from the current directory or, failing that, the repo root."""
    def rel_from(base):
        full = Path(os.path.normpath(base / p))
        # Resolve the directory only: a carried symlink is the link, not its target.
        try:
            return (full.parent.resolve() / full.name).relative_to(root_r)
        except ValueError:
            return None

    cands = [r for r in dict.fromkeys((rel_from(cwd), rel_from(root_r))) if r is not None]
    if not cands:
        raise Fail(f"--carry {p}: path is outside the repo")
    # git decides, not the disk: a deleted file has changes to carry and no path to stat.
    for rel in cands:
        if git("status", "--porcelain", "--", rel.as_posix(), cwd=root_r):
            return rel
    return cands[0]


def _in_worktreeinclude(rel, include):
    return any(rel == inc or rel.is_relative_to(inc) for inc in include)


def branch_name(slug):
    """The branch `start` makes for a slug: `fix-login` is `fix/login`, and a slug without a known prefix is `feat/<slug>`."""
    if "/" in slug:
        return slug
    prefix, _, rest = slug.partition("-")
    return f"{prefix}/{rest}" if prefix in BRANCH_PREFIXES and rest else f"feat/{slug}"


def refresh_existing(root, wt, branch, a):
    """Make the worktree `branch` already has what a new one would be: at the PR's head, or a branch off the
    base with nothing on it yet. Refuses when that would lose or hide work it holds."""
    if not os.path.isdir(wt):   # `is_dir` raises where the user may not look
        raise Fail(other_side(root, branch, wt) or
                   f"{branch} is registered to a worktree whose folder is gone ({wt}): pr-flow teardown {branch}, then start again")
    if a.carry is not None:
        raise Fail(f"{branch} already has a worktree ({wt}); --carry moves edits into a new one only")
    target = branch if a.pr else branch_base(root, branch)
    if a.base and a.base != target:
        raise Fail(f"{branch} already has a worktree, based on {target} and not on {a.base}: {wt}")
    try:
        fetch_tracking(target, root)
    except Fail:
        if a.pr or target == default_base(root):
            raise
        target = default_base(root)   # a stacked base that merged is gone from origin
        fetch_tracking(target, root)
    behind, ahead = map(int, git("rev-list", "--left-right", "--count", f"origin/{target}...HEAD", cwd=wt).split())
    dirty = len(git("status", "--porcelain", "--", ".", NOT_WORK, cwd=wt).splitlines())
    holds = f"{ahead} commit(s) that origin/{target} lacks and {dirty} uncommitted path(s)"
    if a.pr and behind and (ahead or dirty):
        raise Fail(f"{wt} has {branch} checked out, but not at the PR's head: it is {behind} commit(s) behind and "
                   f"holds {holds}. Look at them first; then bring it to origin/{branch} yourself")
    if not a.pr and (ahead or dirty):
        url = pr_for_head(root, branch).get("url")
        raise Fail(f"{branch} already has a worktree with work in it ({holds}{f', PR {url}' if url else ''}): {wt}\n"
                   "to continue that work, use it as it is; for other work, pick another slug")
    if behind:
        git("merge", "-q", "--ff-only", f"origin/{target}", cwd=wt)
    warn(f"worktree for {branch} already exists{f'; moved it {behind} commit(s) up to origin/{target}' if behind else ''}")


def cmd_start(a):
    cwd = Path.cwd()
    ctx = repo_ctx(cwd)
    # Held until exit. Parallel starts (a workflow's isolated agents) otherwise fail on git's
    # no-retry locks: .git/config for the base and tracking writes, and the commit-graph a fetch
    # writes under fetch.writeCommitGraph.
    with open(ctx.common_dir / "pr-flow-start.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        root = ctx.main_root
        if a.pr:
            if a.slug or a.base:
                raise Fail("--pr takes the branch and base from the PR; drop the slug and --base")
            info = json.loads(gh("pr", "view", a.pr, "--json", "headRefName,baseRefName,state,isCrossRepository",
                                 cwd=root))
            if info["state"] != "OPEN" or info["isCrossRepository"]:
                raise Fail(f"PR {a.pr} is {info['state'].lower()} (from a fork: {info['isCrossRepository']}); "
                           "only an open PR whose branch is on origin can be adopted")
            branch, base = info["headRefName"], info["baseRefName"]
        elif not a.slug:
            raise Fail("name a slug (pr-flow start <slug>), or adopt an open PR's branch with pr-flow start --pr <number>")
        else:
            base = a.base or default_base(root)
            if protected(root, a.slug):
                raise Fail(f"{a.slug} is a protected branch name")
            branch = branch_name(a.slug)
        if protected(root, branch):
            raise Fail(f"{branch} is a protected branch name")
        real = ensure_worktree_dirs(root)
        existing = worktree_for_branch(root, branch)
        if existing:
            refresh_existing(root, existing, branch, a)
            print(existing)
            return done("start", "ok", existing)
        fetch_tracking(base, root)
        if a.pr:
            fetch_tracking(branch, root)
        if has_branch(root, branch):
            raise Fail(f"branch {branch} already exists locally but has no worktree; delete it or pick another slug")
        wt = real / branch.replace("/", "-")
        if wt.exists() or any(p.resolve() == wt.resolve() for p, _ in worktrees(root)):
            raise Fail(f"worktree path {wt} already exists for another branch; pick another slug")
        include = worktreeinclude_matches(root)
        # Exclude .worktreeinclude targets from both the dirty check and the stash — they're
        # meant to be copied to the new worktree, not moved out of root (stash would remove the
        # only copy of an untracked one, e.g. .env, until `stash apply` lands it in the worktree
        # instead; and a .worktreeinclude-only diff must not trip the "main is dirty" refusal).
        # A gitignored one is not in either anyway, and `git stash` refuses a pathspec that names it.
        named = [p.as_posix() for p in include]
        ignored = git("check-ignore", "-z", "--stdin", cwd=root, check=False, input="\0".join(named)).split("\0")
        excludes = [f":(exclude){p}" for p in named if p not in ignored] + [NOT_WORK]
        tag = None
        if a.leave_dirty and a.carry is not None:
            raise Fail("--leave-dirty and --carry are mutually exclusive")
        if ctx.is_main:
            dirty = git("status", "--porcelain", "--", ".", *excludes, cwd=root)
            untracked = all(line.startswith("??") for line in dirty.splitlines())
            if dirty and (a.leave_dirty or (untracked and a.carry is None)):
                # Someone else's in-flight edits, or stray untracked files: the worktree branches off
                # origin/<base>, so they neither travel with it nor get touched on main.
                warn(f"left on main (not carried):\n{dirty}")
            elif dirty:
                if a.carry is None:
                    raise Fail(f"{dirty}\nmain checkout has uncommitted changes; rerun with --carry to move "
                               "ALL of them into the new worktree, --carry <path>... for specific ones, "
                               "or --leave-dirty to leave them all on main")
                stash_tag = f"pr-flow start {branch} {secrets.token_hex(4)}"
                # git stash refuses an index with unmerged entries (e.g. a conflicted `pull --autostash`);
                # staging them keeps their conflict markers in the files, to resolve in the worktree.
                unmerged = git("-c", "core.quotePath=false", "diff", "--name-only", "--diff-filter=U",
                               cwd=root).splitlines()
                if a.carry:
                    root_r = root.resolve()
                    carry_rels = [_resolve_carry_path(p, cwd, root_r) for p in a.carry]
                    for raw_p, rel in zip(a.carry, carry_rels):
                        if _in_worktreeinclude(rel, include):
                            raise Fail(f"{raw_p} is a .worktreeinclude target and is copied, not moved; "
                                       "drop it from --carry")
                    carry_args = [rel.as_posix() for rel in carry_rels]
                    for raw_p, rel_s in zip(a.carry, carry_args):
                        if not git("status", "--porcelain", "--", rel_s, cwd=root):
                            raise Fail(f"--carry {raw_p}: no uncommitted changes for that path (typo?)")
                    left = [u for u in unmerged
                            if not any(c in (".", u) or u.startswith(c + "/") for c in carry_args)]
                    if left:
                        again = f"--pr {a.pr}" if a.pr else a.slug
                        raise Fail(f"git stash cannot run while these paths are unmerged: {' '.join(left)}; carry "
                                   f"them too: pr-flow start {again} --carry {' '.join(carry_args + left)}")
                    pathspec, carried_n = carry_args, len(carry_args)
                else:
                    pathspec, carried_n = [".", *excludes], len(dirty.splitlines())
                if unmerged:
                    git("add", "--", *unmerged, cwd=root)
                    warn(f"staged {len(unmerged)} conflicted path(s) with their conflict markers so they can be "
                         "carried; resolve the markers in the worktree")
                git("stash", "push", "-q", "-u", "-m", stash_tag, "--", *pathspec, cwd=root)
                # The exclude pathspec can leave nothing to stash (e.g. the only dirty content was
                # a .worktreeinclude match) — `git stash push` then no-ops ("No local changes to
                # save") without creating an entry. Look it up now, immediately after the push, so
                # that ambiguity is resolved right here rather than surfacing as a bogus "stash
                # apply conflicted" warning later.
                if stash_sha(root, stash_tag) is not None:
                    tag = stash_tag
                    warn(f"carried: {carried_n} path(s)")
            elif a.carry is not None:
                warn("--carry ignored: nothing to carry")
        elif a.carry is not None:
            warn("--carry ignored: run start from the main checkout")
        wt_created = False
        try:
            # An adopted PR continues from its head; new work starts from the base.
            # A new branch gets its upstream from `open`'s push; tracking the base until then would
            # point `git pull` and an upstream-mode `git push` at it. An adopted PR tracks its own branch.
            try:
                git("worktree", "add", "-q", *([] if a.pr else ["--no-track"]), "-b", branch, wt,
                    f"origin/{branch if a.pr else base}", cwd=root)
            except Fail as e:
                # Git runs the repo's post-checkout hook last and ends with the hook's exit code: the worktree is there then.
                if not worktree_for_branch(root, branch):
                    raise
                warn(f"the worktree is made, but this repo's post-checkout hook failed, so what the hook does is missing: {e}")
            wt_created = True
            git("config", f"branch.{branch}.pr-flow-base", base, cwd=root)
            copy_worktreeinclude(root, wt, include)
        except (Fail, OSError) as e:
            if wt_created:
                git("worktree", "remove", "--force", wt, cwd=root, check=False)
                git("branch", "-D", branch, cwd=root, check=False)
            # The carried work is only in the stash at this point: put it back where it came from
            # before failing, so a failed start is a no-op rather than a hidden stash entry.
            if tag:
                sha = stash_sha(root, tag)
                try:
                    git("stash", "apply", "-q", sha, cwd=root)
                    drop_stash(root, tag)
                except Fail as e2:
                    raise Fail(f"{e}\ncarried work is in stash '{tag}' (restore failed: {e2})")
            raise e if isinstance(e, Fail) else Fail(str(e))
        if tag:
            sha = stash_sha(root, tag)
            if sha is None:
                raise Fail(f"stash '{tag}' was created but can no longer be found; check `git stash list` in {root}")
            try:
                git("stash", "apply", "-q", sha, cwd=wt)
                drop_stash(root, tag)
            except Fail as e:
                warn(f"stash apply conflicted; entry '{tag}' kept for you to resolve: {e}")
        print(wt)
        return done("start", "ok", wt)


def pr_for_head(cwd, head):
    """The newest PR whose head is `head` (`branch`, or `owner:branch` from a fork), as gh's
    dict of url, state ("OPEN", "CLOSED", "MERGED") and headRefOid; {} when gh finds none."""
    try:
        return json.loads(gh("pr", "view", head, "--json", "url,state,headRefOid", cwd=cwd))
    except (Fail, ValueError):
        return {}


def tip_in_pr_head(root, branch, pr):
    """True when local `branch` is the PR's head commit or an ancestor of it, so the PR holds
    every local commit. GitHub can move a PR head past the local tip before a merge (Update
    branch, an applied suggestion, a bot commit); a tip with commits the head lacks is other work."""
    head = pr.get("headRefOid")
    try:
        tip = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", cwd=root)
    except Fail:
        return False
    return bool(head and tip) and head_holds(root, head, tip)


def head_holds(root, head, commit):
    """Whether `commit` is a PR's head commit `head` or in its history; `head` need not be here."""
    if commit == head:
        return True

    def is_ancestor():
        return subprocess.run([GIT, "merge-base", "--is-ancestor", commit, head], cwd=root,
                              capture_output=True, timeout=60).returncode

    try:
        rc = is_ancestor()
        if rc not in (0, 1):
            # The head commit is not local yet. Fetched by sha, not refs/pull/<n>/head: a fork
            # clone's origin has no pull refs, and GitHub serves a commit after its branch is deleted.
            subprocess.run([GIT, "fetch", "-q", "origin", head], cwd=root, capture_output=True, timeout=120)
            rc = is_ancestor()
    except subprocess.TimeoutExpired:
        return False
    return rc == 0


FIELDS = ("state,mergeable,mergeStateStatus,reviewDecision,statusCheckRollup,url,headRefOid,number,isDraft,"
          "headRefName,baseRefName,title,isCrossRepository")
BAD = {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE", "STALE"}
OK = {"SUCCESS", "SKIPPED", "NEUTRAL"}
SLEEP_SCALE = float(os.environ.get("PR_FLOW_SLEEP", "1"))
THREADS_Q = (
    "query($o:String!,$r:String!,$n:Int!,$c:String){repository(owner:$o,name:$r){pullRequest(number:$n)"
    "{reviewThreads(first:100,after:$c){pageInfo{hasNextPage,endCursor}nodes{id isResolved isOutdated path line originalLine"
    " comments(first:20){totalCount nodes{url body author{login}}}}}}}}"
)
PR_URL_RE = re.compile(r"https?://[^/]+/([^/]+)/([^/]+)/pull/\d+")


def pr_owner_repo(pr):
    m = PR_URL_RE.match(pr.get("url") or "")
    return (m.group(1), m.group(2)) if m else (None, None)


def poll(cwd, ref=None):
    """The PR for `ref` (a number or URL), or for the checked-out branch when None."""
    return json.loads(gh("pr", "view", *([ref] if ref else []), "--json", FIELDS, cwd=cwd))


def origin_commit(cwd, branch):
    """The commit origin has for `branch` right now, None when it has no such branch. Fails when origin cannot be read."""
    try:
        return (git("ls-remote", "origin", f"refs/heads/{branch}", cwd=cwd, timeout=60).split() or [None])[0]
    except (Fail, subprocess.TimeoutExpired) as e:
        raise Fail(f"could not read origin/{branch}, so nothing was changed; try again ({e})") from e


def pushed_head(cwd, branch):
    """The commit origin actually has for `branch`, or None when it cannot be known.

    Queried fresh each poll via `git ls-remote`: the git protocol is consistent the moment a
    push returns, without transferring objects on every poll, while GitHub's PR object can
    still report the previous headRefOid with its already-green checks. Comparing against this
    is what stops watch from calling a commit green before its CI has even been registered.
    """
    try:
        out = git("ls-remote", "origin", f"refs/heads/{branch}", cwd=cwd, timeout=60)
        if not out:
            return None
        return out.split()[0]
    except (Fail, subprocess.TimeoutExpired) as e:
        warn(f"could not read origin/{branch} ({e}); not checking the PR head against it")
        return None


def _repo_target(owner, repo):
    """`owner/repo` for a gh api path; gh fills the literal placeholder from the current repo."""
    return f"{owner}/{repo}" if owner and repo else "{owner}/{repo}"


def _runs_endpoint(sha, per_page, owner=None, repo=None):
    return f"repos/{_repo_target(owner, repo)}/actions/runs?head_sha={sha}&per_page={per_page}"


def workflow_runs_for(cwd, sha, owner=None, repo=None):
    """How many GitHub Actions workflow runs exist for `sha`, or None when gh cannot say.

    A push that matches any workflow trigger registers a (queued) run within seconds, well
    before that run's check-runs reach the PR's statusCheckRollup. Zero runs for a head that
    GitHub already reports mergeable therefore means no CI applies to this PR at all (the
    docs-only PR under paths-filtered workflows), not "CI has not registered yet".
    """
    try:
        out = gh("api", _runs_endpoint(sha, 1, owner, repo), "--jq", ".total_count", cwd=cwd)
        return int(out.strip())
    except (Fail, subprocess.TimeoutExpired, ValueError) as e:
        warn(f"could not list workflow runs for {str(sha)[:7]} ({e}); falling back to the no-checks grace window")
        return None


def _strip_yaml_comment(line):
    in_s = in_d = False
    i = 0
    while i < len(line):
        ch = line[i]
        if in_s:
            if ch == "'":
                if i + 1 < len(line) and line[i + 1] == "'":
                    i += 2
                    continue
                in_s = False
        elif in_d:
            if ch == "\\" and i + 1 < len(line):
                i += 2
                continue
            if ch == '"':
                in_d = False
        else:
            if ch == "'":
                in_s = True
            elif ch == '"':
                in_d = True
            elif ch == "#" and (i == 0 or line[i - 1] in (" ", "\t")):
                return line[:i]
        i += 1
    return line


# Events whose runs land on a PR's head. The review events start CI on an approval, after the PR
# already reads mergeable.
CI_EVENTS = ("pull_request", "pull_request_target", "push", "pull_request_review", "pull_request_review_comment")
FILTERS = ("branches", "branches-ignore", "tags", "tags-ignore", "paths", "paths-ignore")


def _indent(line):
    return len(line) - len(line.lstrip(" \t"))


def _mapping(lines):
    """[(key, inline value, nested lines)] for the YAML mapping (or `- item` list) in `lines`."""
    rows = [l for l in lines if l.strip()]
    out = []
    is_list = bool(rows) and rows[0].lstrip().startswith("-")
    for l in rows:
        # YAML lets a key's `- item` list sit at the key's own indent.
        if out and (_indent(l) > _indent(rows[0]) or (not is_list and l.lstrip().startswith("-"))):
            out[-1][2].append(l)
        elif _indent(l) == _indent(rows[0]):
            s = l.strip()
            if s.startswith("-"):
                out.append((s[1:].strip().strip("'\""), s[1:].strip(), []))  # the item, and as written
            else:
                k, _, v = s.partition(":")
                out.append((k.strip().strip("'\""), v.strip(), []))
    return out


def _opaque(v):
    """A YAML key or value this line reader does not interpret: an anchor, alias, tag, block scalar,
    merge key, flow mapping or a flow list over several lines. Only a plain or quoted scalar and a
    one-line `[...]` are read."""
    return v[:1] in tuple("&*!|>{%@`?<") or (v.startswith("[") and not v.endswith("]"))


def _yaml_list(val, nested):
    """The items of a one-line `[...]` list, a scalar or a block list; None for a form this does not read."""
    if val.startswith("["):
        raw = [x.strip() for x in val.strip("[]").split(",") if x.strip()]
    else:
        raw = [val] if val else [written for _, written, _ in _mapping(nested)]
    if _opaque(val) or any(map(_opaque, raw)):
        return None
    return [x.strip("'\"") for x in raw]


def _patterns(val, nested):
    """A filter's patterns; None when the list, or any pattern in it, cannot be read."""
    items = _yaml_list(val, nested)
    try:
        for p in items or ():
            re.compile(_filter_re(p.removeprefix("!")))
    except re.error:
        return None
    return items


def workflow_events(text):
    """{event: {filter: [patterns]}} for each CI_EVENTS trigger in a workflow's top-level `on:`.

    Line-based on purpose (stdlib only). A form it does not read counts as the event with no
    filters (or, for the whole `on:`, as every event), erring towards "CI runs"."""
    val, block = None, None
    for line in (_strip_yaml_comment(l) for l in text.splitlines()):
        if block is None:
            m = re.match(r"""^['"]?(on|true)['"]?\s*:(.*)$""", line)
            if m:
                val, block = m.group(2).strip(), []
        elif line.strip() and not line.startswith((" ", "\t", "- ")) and line.rstrip() != "-":
            break
        else:
            block.append(line)
    if val is None or block is None:
        return {}
    if val.startswith("{") and val.endswith("}"):
        return {e: {} for e in CI_EVENTS if re.search(rf"\b{e}\b", val)}
    if val:
        events = _yaml_list(val, [])
        return {e: {} for e in (CI_EVENTS if events is None else events) if e in CI_EVENTS}
    rows = _mapping(block)
    if any(_opaque(key) for key, _, _ in rows):
        return {e: {} for e in CI_EVENTS}  # e.g. a `<<:` merge key brings in events this cannot see
    out = {}
    for key, v, nested in rows:
        if key in CI_EVENTS:
            filters = {} if _opaque(v) else {f: _patterns(fv, fn) for f, fv, fn in _mapping(nested) if f in FILTERS}
            out[key] = {} if None in filters.values() else filters
    return out


def _filter_re(pat):
    """GitHub's filter syntax: `*` stays inside a path segment, `**` crosses them, `?`, `+` and
    `[...]` act as in a regex, and `\\` makes the next character literal."""
    out, i = "", 0
    while i < len(pat):
        if pat[i] == "\\" and i + 1 < len(pat):
            out, i = out + re.escape(pat[i + 1]), i + 2
        elif pat[i] == "[" and (j := pat.find("]", i + 1)) > i:
            out, i = out + pat[i:j + 1], j + 1
        elif pat.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pat.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pat[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + (pat[i] if pat[i] in "?+[]" else re.escape(pat[i])), i + 1
    return out


def _matches(patterns, value):
    """The last pattern that matches decides; a `!` pattern excludes."""
    hit = False
    for p in patterns:
        if re.fullmatch(_filter_re(p.removeprefix("!")), value):
            hit = not p.startswith("!")
    return hit


def _event_runs(event, filters, list_changed, branch, base):
    keys = filters.keys()
    if event == "push" and {"tags", "tags-ignore"} & keys and not {"branches", "branches-ignore"} & keys:
        return False  # a tags-only push trigger never fires on a branch push
    ref = branch if event == "push" else base
    if "branches" in keys and not _matches(filters["branches"], ref):
        return False
    if "branches-ignore" in keys and _matches(filters["branches-ignore"], ref):
        return False
    if event == "push" or not {"paths", "paths-ignore"} & keys:
        # A push's path filter is matched against that push's own diff, which a merge or rebase
        # from the base widens past the PR's; it is not known here.
        return True
    changed = list_changed()
    if changed is None:
        return True
    if "paths" in keys and not any(_matches(filters["paths"], p) for p in changed):
        return False
    return not ("paths-ignore" in keys and all(_matches(filters["paths-ignore"], p) for p in changed))


def _workflow_texts(ctx, cwd, head, base):
    """[(name, text)] for every copy of a workflow GitHub may run on this PR: the head's, the
    base's (pull_request runs the PR's merge commit, which holds a workflow the base gained after
    the branch was cut), the default branch's (pull_request_target runs that one), and the
    working tree's."""
    root = Path(git("rev-parse", "--show-toplevel", cwd=cwd))
    out = [(f.name, f.read_text()) for f in sorted((root / ".github" / "workflows").glob("*.y*ml"))]
    fetch_tracking(base, cwd)
    ensure_commit(ctx, cwd, head)
    for ref in dict.fromkeys([head, f"origin/{base}", f"origin/{default_base(root)}"]):
        for path in git("ls-tree", "--name-only", ref, "--", ".github/workflows/", cwd=cwd).splitlines():
            if path.endswith((".yml", ".yaml")):
                out.append((f"{ref}:{path}", git("show", f"{ref}:{path}", cwd=cwd)))
    return out


def ci_workflow(ctx, cwd, head, base):
    """The first workflow that runs on this head, or None.

    A workflow runs when a trigger in CI_EVENTS admits the branch and the files the PR changes.
    Only None makes zero Actions runs mean "no CI applies"; with a workflow that runs, zero runs
    only means GitHub has not registered it yet (seen minutes late). A workflow that cannot be
    read counts as one that runs.
    """
    try:
        texts = _workflow_texts(ctx, cwd, head, base)
    except (Fail, OSError, subprocess.TimeoutExpired) as e:
        return f"(workflows unreadable: {e})"
    # Listed only for a trigger with a path filter, and then once.
    list_changed = functools.cache(lambda: changed_paths(ctx, cwd, head, base))
    for name, text in texts:
        if any(_event_runs(e, flt, list_changed, ctx.branch, base) for e, flt in workflow_events(text).items()):
            return name
    return None


def required_checks(cwd, base, owner=None, repo=None):
    """Check names branch protection or a ruleset requires on `base`; None when gh cannot say."""
    target = _repo_target(owner, repo)
    try:
        out = gh("api", f"repos/{target}/branches/{base}", "--jq",
                 ".protection.required_status_checks.contexts // [] | .[]", cwd=cwd)
        try:
            out += "\n" + gh("api", f"repos/{target}/rules/branches/{base}", "--jq",
                             '.[] | select(.type == "required_status_checks") '
                             '| .parameters.required_status_checks[].context', cwd=cwd)
        except Fail as e:
            # GitHub's 403 for a private repo on the Free plan, which cannot have rulesets at all.
            if "Upgrade to GitHub Pro" not in str(e):
                raise
    except (Fail, subprocess.TimeoutExpired) as e:
        warn(f"could not read the checks {base} requires ({e}); zero Actions runs will not count as no CI")
        return None
    return {n for n in out.splitlines() if n}


RUN_ID = re.compile(r"/actions/runs/(\d+)(?:/job/(\d+))?")
# Checks that wait on a person, not on CI: an ownership action's owner approval, and Chromatic's
# commit statuses, which stay PENDING after its build passes until someone accepts the changes.
# Watching for them to finish only runs out the timeout.
HUMAN_GATES = {"ownership", "UI Review", "UI Tests"}
AWAITING = "ci-green-awaiting-review"
# Polls of a CI-complete head whose mergeability GitHub still reports UNKNOWN before giving up.
MAX_UNKNOWN_POLLS = 10
APPROVAL_POLL = 300   # seconds between looks while only a person's approval is missing


def check_outcome(c):
    return (c.get("conclusion") or c.get("state") or "").upper()


def check_name(c):
    return c.get("name") or c.get("context")


def _run_job(c):
    m = RUN_ID.search(c.get("detailsUrl") or "")
    return (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)


def run_id(c):
    return _run_job(c)[0]


def live_checks(pr):
    """statusCheckRollup keeping only the newest run of each workflow job.

    A concurrency group that cancels a duplicate trigger, a second trigger on the same head, or
    a re-run of failed jobs (same run, new job id) leaves the older entries in the rollup; only
    the newest says anything about the commit, whatever the older ones concluded.
    """
    checks = pr.get("statusCheckRollup") or []
    newest = {}
    for c in checks:
        key = (c.get("workflowName"), check_name(c))
        newest[key] = max(newest.get(key, (0, 0)), _run_job(c))
    return [c for c in checks if _run_job(c) == newest[(c.get("workflowName"), check_name(c))]]


WORKFLOW_FILE = ".github/workflows/"   # in the path of a run of a repo's own workflow, or of one that an organisation requires


def newest_runs(cwd, sha, owner=None, repo=None):
    """The newest run of each workflow for `sha`.

    A run that waits for its concurrency group, as after a second push, has no jobs yet. So the
    rollup shows neither that it replaced a cancelled run nor that its checks are still to come.

    A nameless `BuildFailed` run says that GitHub could not start the workflows of an event. It is
    kept only if no `pull_request` workflow ever ran on `sha`: GitHub also leaves one beside, and
    even after, real runs that passed, and for events that no workflow of the repo runs on.
    """
    try:
        runs = json.loads(gh("api", _runs_endpoint(sha, 100, owner, repo),
                             "--jq", "[.workflow_runs[] | {id, name, path, event, workflow_id, status, conclusion}]", cwd=cwd))
    except (Fail, subprocess.TimeoutExpired, ValueError) as e:
        warn(f"could not list workflow runs for {str(sha)[:7]} ({e})")
        raise _Retry from e
    newest, unstarted, started = {}, [], False
    for r in sorted(runs, key=lambda r: r["id"]):
        if r["path"] != "BuildFailed":
            newest[r["workflow_id"]] = r
            started |= r["event"] == "pull_request" and WORKFLOW_FILE in r["path"]
        elif r["event"] == "pull_request":
            unstarted = [{**r, "name": r["path"]}]
    return [*newest.values(), *([] if started else unstarted)]


def graphql(cwd, query, *args):
    try:
        out = json.loads(gh("api", "graphql", "-f", f"query={query}", *args, cwd=cwd))
    except ValueError as e:
        raise Fail(f"invalid JSON from graphql: {e}") from e
    if not isinstance(out, dict):
        raise Fail("unexpected graphql response type")
    if out.get("errors"):
        msgs = "; ".join(str(e.get("message", e)) for e in out["errors"] if isinstance(e, dict)) or str(out["errors"])
        raise Fail(f"graphql errors: {msgs}")
    return out.get("data") or {}


def review_threads(cwd, number, owner=None, repo=None):
    if not (owner and repo):
        owner, repo = gh("repo", "view", "--json", "owner,name", "--jq", '.owner.login+" "+.name', cwd=cwd).split()
    threads, cursor = [], None
    while True:
        data = graphql(cwd, THREADS_Q, "-f", f"o={owner}", "-f", f"r={repo}", "-F", f"n={number}",
                       *(["-f", f"c={cursor}"] if cursor else []))
        pr_node = (data.get("repository") or {}).get("pullRequest")
        if not isinstance(pr_node, dict) or not isinstance(pr_node.get("reviewThreads"), dict):
            raise Fail(f"pullRequest #{number} missing from graphql response")
        rt = pr_node["reviewThreads"]
        threads += rt.get("nodes") or []
        page = rt.get("pageInfo") or {}
        if not (page.get("hasNextPage") and page.get("endCursor")):
            return threads
        cursor = page["endCursor"]


def replaced_checks(checks, runs):
    """The cancelled checks whose workflow has a newer run on the head. `runs`: a call for `newest_runs`."""
    cancelled = [c for c in checks if check_outcome(c) == "CANCELLED"]
    newest = runs() if cancelled else []
    return [c for c in cancelled if any(r["name"] == c.get("workflowName") and r["id"] > run_id(c) for r in newest)]


def silent_runs(checks, runs):
    """(failed, unfinished): the newest runs that have not passed, though no check in `checks` says so, as text.

    A run that waits for its concurrency group has no jobs yet, and if it is cancelled there it never gets any. A run
    that a maintainer has to approve, as a new contributor's, has "ended" too, but it waits. A run of no workflow
    file does not count, such as a review that GitHub runs by itself: the PR never lists it. `runs`: a call for
    `newest_runs`."""
    told = {run_id(c) for c in checks if check_outcome(c) not in OK}
    failed, unfinished = [], []
    for r in runs():
        state = r["conclusion"] or r["status"]
        counts = WORKFLOW_FILE in r["path"] or r["path"] == "BuildFailed"
        if counts and state.upper() not in OK and r["id"] not in told:
            ended = state.upper() in BAD - {"ACTION_REQUIRED"}
            (failed if ended else unfinished).append(f"{r['name']} ({state}, run {r['id']})")
    return failed, unfinished


def unresolved_threads(cwd, number, owner=None, repo=None):
    """(unresolved, unresolved but outdated) review threads."""
    outdated = [bool(t.get("isOutdated")) for t in review_threads(cwd, number, owner, repo) if not t.get("isResolved")]
    return outdated.count(False), outdated.count(True)


def human_gated(pr):
    """Why the PR waits on a person once CI is done: pending approval checks, a required review."""
    gates = [check_name(c) for c in live_checks(pr) if check_name(c) in HUMAN_GATES and check_outcome(c) not in OK]
    if pr.get("mergeStateStatus") == "BLOCKED" and pr.get("reviewDecision") == "REVIEW_REQUIRED":
        gates.append("required review")
    return gates


APPROVALS_Q = ("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n)"
               "{latestOpinionatedReviews(first:50){nodes{state commit{oid}author{__typename}}}}}}")


def approved_by_a_person(cwd, pr):
    """Whether a person approved this head. An older commit's approval counts only where the repo requires reviews and
    still calls the PR approved: whether a push voids an approval is that repo's rule."""
    owner, repo = pr_owner_repo(pr)
    data = graphql(cwd, APPROVALS_Q, "-f", f"o={owner}", "-f", f"r={repo}", "-F", f"n={pr['number']}")
    reviews = data["repository"]["pullRequest"]["latestOpinionatedReviews"]["nodes"]
    return any(r["state"] == "APPROVED" and (r.get("author") or {}).get("__typename") == "User"
               and (pr.get("reviewDecision") == "APPROVED" or (r.get("commit") or {}).get("oid") == pr.get("headRefOid"))
               for r in reviews)


def classify(pr, unresolved, runs, required=None, draft_mode=False, checks_settled=False):
    """Terminal verdict for a PR snapshot, or None to keep polling.

    `required`: check names branch protection requires (None when unknown); one not reported
    yet is CI still to come, not a pass. `checks_settled`: cmd_watch has already waited out an
    empty rollup, so no checks now means none are coming."""
    if pr.get("state") == "MERGED":
        return "merged"
    if pr.get("state") == "CLOSED":
        return "closed"
    checks = live_checks(pr)
    replaced = replaced_checks(checks, runs)
    if any(check_outcome(c) in BAD and c not in replaced for c in checks):
        return "checks-failed"
    if pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") == "DIRTY":
        return "conflict"
    if any(check_outcome(c) not in OK and check_name(c) not in HUMAN_GATES for c in checks):
        return None
    if required and required - {check_name(c) for c in checks}:
        return None
    if "UNKNOWN" in (pr.get("mergeable"), pr.get("mergeStateStatus")):
        return "mergeable-unknown"
    if pr.get("reviewDecision") == "CHANGES_REQUESTED":
        return "review"
    if unresolved() > 0:
        return "review"
    if not checks and not checks_settled:
        # No status checks have been reported for this head at all — could be a repo with no
        # CI, or (far more often) the gap between `open`'s push and GitHub Actions registering
        # its check runs. cmd_watch turns this into "keep polling for a grace window, then
        # classify again with checks_settled" rather than trusting it on the first poll;
        # classify() stays pure and just names the ambiguity. It comes before the verdicts
        # below because each of them says CI is done ("CI is green; waiting on required review").
        return "green-no-checks"
    failed, unfinished = silent_runs(checks, runs)
    if failed or unfinished:
        return "checks-failed" if failed else None
    if human_gated(pr) or (pr.get("isDraft") and not draft_mode):
        # Marking a draft ready is a person's step (or --merge's), never a fix round.
        return AWAITING
    # mergeStateStatus BEHIND is left green here: every merge method lands the change on the
    # current base, so a head that's merely behind needs no action before merging.
    if pr.get("mergeStateStatus") == "BLOCKED":
        return "review"
    return "green"


def state_path(ctx, branch):
    d = ctx.common_dir / "pr-flow"
    d.mkdir(exist_ok=True)
    return d / (branch.replace("/", "%2F") + ".json")


def load_state(ctx, branch, number):
    p = state_path(ctx, branch)
    try:
        st = json.loads(p.read_text())
    except (OSError, ValueError):
        st = {}
    if st.get("pr") != number:
        st = {"pr": number, "attempts": 0}
    return st


def save_state(ctx, branch, st):
    path = state_path(ctx, branch)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(st))
    os.replace(tmp, path)


# What an `##[error]` line opens with when GitHub failed and not the change. A failing test leaves an error line of
# its own (`Process completed with exit code 1.`), so a job counts only when every one of them is GitHub's.
GITHUB_FAULTS = {
    "limit": re.compile(r"(HttpError: )?(API rate limit exceeded for|You have exceeded a secondary rate limit)"),
    "outage": re.compile(r"The runner has received a shutdown signal|No server is currently available to service your request|"
                         r"fatal: unable to access 'https://github\.com/[^']*': The requested URL returned error: 5\d\d")}
GIT_EXITED = re.compile(r"The process '[^']*/git' failed with exit code \d+")   # follows actions/checkout's own error line
FAIL_SETTLE = 180          # seconds other checks get to finish once one failed, so one round names them all
RERUN_WAIT = {"limit": 1200, "outage": 60}   # seconds from the failure to its one rerun


def job_log(cwd, job, owner, repo):
    args = ["api", f"repos/{owner}/{repo}/actions/jobs/{job}/logs"]
    try:
        # A runner echoes each script in colour, and gh 2.108 refuses to print that without the flag.
        return gh(*args, "--allow-escape-sequences", cwd=cwd, errors="replace", timeout=60)
    except Fail as e:
        if "unknown flag" not in str(e):
            raise
        return gh(*args, cwd=cwd, errors="replace", timeout=60)


def github_fault(cwd, c, owner, repo):
    """"limit" or "outage" when every error a failed Actions job logged is GitHub's own, else None."""
    job = _run_job(c)[1]
    if not (job and owner):
        return None
    try:
        log = job_log(cwd, job, owner, repo)
    except (Fail, subprocess.TimeoutExpired) as e:
        warn(f"could not read the log of {check_name(c)} ({e}); taking its failure as the change's")
        return None
    errors = [line for line in re.findall(r"##\[error\](.*)", log) if not GIT_EXITED.match(line)]
    kinds = {next((kind for kind, said in GITHUB_FAULTS.items() if said.match(line)), None) for line in errors}
    return None if not kinds or None in kinds else "limit" if "limit" in kinds else "outage"


def run_attempt(cwd, run, owner, repo):
    """(attempt, ended) of a workflow run."""
    attempt, status = gh("api", f"repos/{owner}/{repo}/actions/runs/{run}", "--jq", "[.run_attempt, .status] | @tsv",
                         cwd=cwd, timeout=60).split("\t")
    return int(attempt), status == "completed"


BASE_CHECKS_Q = ("query($o:String!,$r:String!,$b:String!){repository(owner:$o,name:$r){ref(qualifiedName:$b){target{"
                 "... on Commit{history(first:10){nodes{statusCheckRollup{contexts(first:100){nodes{"
                 "... on CheckRun{name conclusion checkSuite{workflowRun{workflow{name}}}}"
                 "... on StatusContext{context state}}}}}}}}}}}")


def red_on_base(cwd, base, owner, repo):
    """{(workflow, check name)} whose newest result on `base`'s last commits is a failure (a skipped or cancelled
    run is no result)."""
    try:
        out = json.loads(gh("api", "graphql", "-f", f"query={BASE_CHECKS_Q}", "-f", f"o={owner}", "-f", f"r={repo}",
                            "-f", f"b=refs/heads/{base}", cwd=cwd))
        commits = out["data"]["repository"]["ref"]["target"]["history"]["nodes"]
    except (Fail, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as e:
        warn(f"could not read the checks on {base} ({e})")
        return set()
    newest = {}
    for commit in commits:
        for c in ((commit.get("statusCheckRollup") or {}).get("contexts") or {}).get("nodes") or []:
            if (outcome := check_outcome(c)) in (BAD | {"SUCCESS"}) - {"CANCELLED", "STALE"}:
                run = (c.get("checkSuite") or {}).get("workflowRun") or {}
                newest.setdefault(((run.get("workflow") or {}).get("name"), check_name(c)), outcome)
    return {key for key, outcome in newest.items() if outcome in BAD}


def split_checks(pr):
    """(failed, still running) checks of the head; an approval check waits on a person, it does not run."""
    checks = live_checks(pr)
    return ([c for c in checks if check_outcome(c) in BAD],
            [c for c in checks if check_outcome(c) not in BAD | OK and check_name(c) not in HUMAN_GATES])


def print_failed_checks(pr, cwd, base, faults, silent):
    """What failed, what is still running, and which failures are not this change's."""
    failed, running = split_checks(pr)
    names = ", ".join(str(check_name(c)) for c in running[:5]) + (", ..." if len(running) > 5 else "")
    if failed:
        print(f"{len(failed)} check(s) failed: {', '.join(str(check_name(c)) for c in failed)}"
              + (f"\n{len(running)} still running, which may fail too: {names}" if running else ""))
    if silent:
        print(f"workflow run(s) that ended without passing and show no failed check: {', '.join(silent)}; rerun them "
              "(`gh run rerun <id>`)")
    owner, repo = pr_owner_repo(pr)
    red = red_on_base(cwd, base, owner, repo) if owner else set()
    for c in failed:
        if (c.get("workflowName"), check_name(c)) in red:
            print(f"{check_name(c)} also fails on {base}: look there before changing this PR")
        if fault := faults.get(c.get("detailsUrl")):
            print(f"{check_name(c)} failed on a GitHub {fault}, not on the change; once GitHub answers again: "
                  f"gh run rerun {run_id(c)} --failed -R {owner}/{repo}")
    print_failed_logs(pr, cwd)


def print_failed_logs(pr, cwd):
    seen = set()
    owner, repo = pr_owner_repo(pr)
    repo_flag = ["-R", f"{owner}/{repo}"] if owner and repo else []
    for c in live_checks(pr):
        if check_outcome(c) not in BAD:
            continue
        url = c.get("detailsUrl") or c.get("targetUrl") or ""
        print(f"--- failed: {check_name(c)} {url}")
        rid = run_id(c)
        if rid:
            if rid in seen:
                continue
            seen.add(rid)
            try:
                log = gh("run", "view", str(rid), "--log-failed", *repo_flag, cwd=cwd)
                lines = log.splitlines()[-200:]
                print("\n".join(lines) if lines else "(no log output)")
            except (Fail, subprocess.TimeoutExpired) as e:
                warn(f"could not fetch log for run {rid}: {e}")


# refUpdateRule is the part of the classic branch protection that GitHub shows without admin rights; `rules` are the rulesets'.
METHODS_Q = ("query($o:String!,$r:String!,$b:String!){repository(owner:$o,name:$r){mergeCommitAllowed rebaseMergeAllowed "
             "squashMergeAllowed ref(qualifiedName:$b){refUpdateRule{requiresLinearHistory requiresSignatures}"
             "rules(first:100){nodes{type parameters{... on PullRequestParameters{allowedMergeMethods}}}}}}}")
# What forbids a method, in the words of the protection and of a ruleset. GitHub signs the commits that it makes itself,
# but not those that a rebase copies.
FORBIDS = {"merge": ("requiresLinearHistory", "REQUIRED_LINEAR_HISTORY"),
           "rebase": ("requiresSignatures", "REQUIRED_SIGNATURES")}


def merge_methods(cwd, base, pr=None):
    """The `gh pr merge` methods that the repo allows and the rules of its branch `base` do not forbid, in the order
    pr-flow prefers them: merge commit, rebase, squash. Reads `pr`'s repo when given (it may not be the cwd's), else the
    cwd's."""
    owner, name = pr_owner_repo(pr or {})
    # gh fills in the cwd's repo with -F only, which would make a number of a repo named 2048.
    where = ["-f", f"o={owner}", "-f", f"r={name}"] if owner else ["-F", "o={owner}", "-F", "r={repo}"]
    repo = graphql(cwd, METHODS_Q, *where, "-f", f"b=refs/heads/{base}")["repository"]
    ref = repo["ref"] or {}   # a rule that GitHub does not show forbids nothing here; the merge itself then says so
    rules = (ref.get("rules") or {}).get("nodes") or []
    on = {r["type"] for r in rules} | {name for name, value in (ref.get("refUpdateRule") or {}).items() if value}
    limits = [some for r in rules if (some := (r["parameters"] or {}).get("allowedMergeMethods"))]
    return [method for method, key in (("merge", "mergeCommitAllowed"), ("rebase", "rebaseMergeAllowed"),
                                       ("squash", "squashMergeAllowed"))
            if repo[key] and on.isdisjoint(FORBIDS.get(method, ())) and all(method.upper() in some for some in limits)]


NO_METHOD = "the base branch takes none of the merge methods that this repo allows"
NO_REBASE = ("GitHub cannot rebase this branch: one of its commits conflicts with the base by itself, a merge commit "
             "on it holds a conflict that was solved there, it has over 100 commits, or a rule of the base branch "
             "forbids it")
NOT_SAID = "GitHub has not said yet whether it can rebase this branch, which is how this repo merges"
UNREAD = "could not read whether this PR can land the way the repo merges"
ONLY_REBASE = "the base branch takes PRs by rebase only, and GitHub may refuse that once the base is merged in here"
HOLDS_MERGED = "it holds commits of a merged PR, and this repo merges by rebase, which may land them again"


def rebaseable(cwd, pr):
    """Whether GitHub can land `pr` by a rebase merge; None while it does not say. `mergeable` tells that of a merge
    commit only. A rebase merge copies the branch's commits onto the base and leaves its merge commits out. GitHub
    refuses it when a commit conflicts, and when the files would not be those of a merge."""
    owner, repo = pr_owner_repo(pr)
    return {"true": True, "false": False}.get(gh("api", f"repos/{owner}/{repo}/pulls/{pr['number']}", "--jq",
                                                 f'select(.head.sha == "{pr["headRefOid"]}") | .rebaseable', cwd=cwd))


def method_for(cwd, pr, base):
    """(the method that lands `pr` on `base`, why the one that pr-flow prefers there does not). Without a method the
    reason says why none does; without a reason too, GitHub has not said yet whether it can rebase the branch."""
    methods = merge_methods(cwd, base, pr)
    if not methods:
        return None, NO_METHOD
    can = methods[0] != "rebase" or rebaseable(cwd, pr)
    if can is False:
        return "squash" if "squash" in methods else None, NO_REBASE
    return methods[0] if can else None, ""


def known_methods(cwd, base, pr=None):
    """`merge_methods`, or none when gh cannot say."""
    try:
        return merge_methods(cwd, base, pr)
    except Fail as e:
        warn(f"could not read the repo's merge methods ({e}); assuming that it takes a merge commit on the branch")
        return []


def default_branch(cwd, pr):
    """The default branch of `pr`'s own repo, asked of GitHub: the checkout can be another repo's, or older than a rename."""
    owner, repo = pr_owner_repo(pr)
    return gh("repo", "view", f"{owner}/{repo}", "--json", "defaultBranchRef", "--jq", ".defaultBranchRef.name", cwd=cwd)


def compare(cwd, pr, branch, commit, jq):
    """What GitHub says of `commit` beside `branch` in `pr`'s own repo; origin here can be a fork, or another repo."""
    owner, repo = pr_owner_repo(pr)
    return gh("api", "--paginate", f"repos/{owner}/{repo}/compare/{branch}...{commit}?per_page=100", "--jq", jq, cwd=cwd)


def brought_along(cwd, pr, base):
    """The other open PRs whose newest commit a merge of `pr` into `base` lands, so that their change goes in with it."""
    owner, repo = pr_owner_repo(pr)
    # A PR at this very commit, as a backport is, makes the same change and not another one.
    lands = set(compare(cwd, pr, base, pr["headRefOid"], ".commits[].sha").split()) - {pr["headRefOid"]}
    rows = json.loads(gh("pr", "list", "-R", f"{owner}/{repo}", "--state", "open", "--limit", "1000", "--json",
                         "number,url,title,headRefOid", cwd=cwd))
    # By number too: right after a push the list can still have this PR at its commit before that.
    return [r for r in rows if r["headRefOid"] in lands and r["number"] != pr["number"]]


def landed(cwd, pr, branch):
    """(the commit that the merged `pr` became, whether `branch` has it: None when GitHub does not say)."""
    commit, there = None, None
    for _ in range(5):   # the branch can lag the merge, as the PR object does
        try:
            commit = gh("pr", "view", pr["url"], "--json", "mergeCommit", "--jq", ".mergeCommit.oid", cwd=cwd)
            there = compare(cwd, pr, branch, commit, ".status") in ("behind", "identical")
        except (Fail, subprocess.TimeoutExpired) as e:
            there = None
            warn(f"could not look for the merge on {branch} ({e}); retrying")
        if there:
            break
        time.sleep(2 * SLEEP_SCALE)
    return commit, there


def stacked_on(cwd, branch):
    """URLs of open PRs whose base is `branch`; [] when gh cannot say."""
    try:
        return gh("pr", "list", "--base", branch, "--state", "open", "--json", "url", "--jq", ".[].url",
                  cwd=cwd).split()
    except Fail as e:
        warn(f"could not list PRs based on {branch} ({e}); not checking for a stack")
        return []


def why_rewrite(cwd, branch, base):
    """Why a stack makes bringing `branch` up to date with `base` rewrite its pushed commits; "" without a stack."""
    if above := stacked_on(cwd, branch):
        return f"{len(above)} open PR(s) are stacked on it: {', '.join(above)}"
    return "" if protected(cwd, base) else f"it is stacked on {base}"


def sync_hint(ctx, cwd, base, why=""):
    """The command that brings the branch up to date with `base`. `why`: a reason to rewrite it, besides a stack."""
    command = f"pr-flow -C {ctx.main_root} sync {ctx.branch}"
    if why := why_rewrite(cwd, ctx.branch, base) or why:
        return f"once the user says go to a rebase and force-push ({why}): {command} --rebase"
    return f"{command} (merges origin/{base} in and pushes)"


def do_merge(cwd, pr, method, deadline):
    for left in (2, 1, 0):
        try:
            # The URL, not the number: a bare number resolves in the cwd's repo, which may hold its own
            # already-merged PR of that number — gh then warns and exits 0 without merging this one.
            gh("pr", "merge", pr.get("url") or str(pr["number"]), f"--{method}", "--match-head-commit", pr["headRefOid"], cwd=cwd)
            break
        except Fail as e:
            if left and "Base branch was modified" in str(e):
                # Another PR merged in the same second; GitHub asks for the same call again.
                warn("the base moved while merging; trying again")
                time.sleep(3 * SLEEP_SCALE)
                continue
            raise Fail(f"gh pr merge --{method} refused: {e}\nlikely causes: the head moved since watch saw it green "
                       "(run watch again), or a branch-protection rule is unmet (approval, up-to-date branch, "
                       "required check, allowed merge method)")
    # gh reported the merge done, but the PR object can lag the write for a few seconds — the
    # same read-after-write gap watch guards against on headRefOid. Give it a few reads.
    last_state = None
    for _ in range(5):
        try:
            after = poll(cwd, pr.get("url"))
        except (Fail, subprocess.TimeoutExpired) as e:
            warn(f"post-merge read failed ({e}); retrying")
        else:
            last_state = after.get("state")
            if last_state == "MERGED":
                break
        time.sleep(2 * SLEEP_SCALE)
    else:
        # A PR GitHub holds in a merge queue (or for auto-merge) stays OPEN until the queue's
        # own CI passes; wait on it for what is left of watch's --timeout.
        queued, unread = None, 0
        while True:
            try:
                last_state, q = merge_queue_state(cwd, pr)
                unread = 0
            except _Retry as e:
                # A PR waiting in the queue is not lost by one failed read of it.
                unread += 1
                warn(str(e))
                if unread >= 5:
                    raise Fail("merge requested, but the merge queue state could not be read 5 times in a row; "
                               "not tearing down — watch again once gh answers")
                time.sleep(15 * SLEEP_SCALE)
                continue
            if last_state == "MERGED":
                break
            if q in (None, "UNMERGEABLE"):
                raise Fail(f"merge requested but PR state is still {last_state or 'unknown'} after 5 reads"
                           f"{' and the merge queue calls it UNMERGEABLE' if q else ''}; not tearing down")
            if time.time() >= deadline:
                print(f"PR is still waiting in the merge queue ({q}) at the watch timeout; not tearing down — "
                      "watch again to keep waiting")
                return "timeout"
            if q != queued:
                print(f"PR is in the merge queue ({q}); waiting for it to merge")
                queued = q
            time.sleep(15 * SLEEP_SCALE)
    print(f"merged {pr.get('url', '')}")
    return "merged"


MERGE_QUEUE_Q = ("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n)"
                 "{state,isInMergeQueue,mergeQueueEntry{state},autoMergeRequest{enabledAt}}}}")


def merge_queue_state(cwd, pr):
    """(PR state, why GitHub holds it): its merge-queue entry state (QUEUED, AWAITING_CHECKS,
    MERGEABLE, UNMERGEABLE, LOCKED), AUTO_MERGE when auto-merge is armed instead, or None when
    GitHub holds it for neither. Raises _Retry when gh cannot say."""
    owner, repo = pr_owner_repo(pr)
    try:
        out = json.loads(gh("api", "graphql", "-f", f"query={MERGE_QUEUE_Q}", "-f", f"o={owner}", "-f", f"r={repo}",
                            "-F", f"n={pr['number']}", cwd=cwd))
        node = out["data"]["repository"]["pullRequest"]
    except (Fail, subprocess.TimeoutExpired, ValueError, KeyError, TypeError) as e:
        raise _Retry(f"could not read the merge queue state ({e})") from e
    if node.get("isInMergeQueue"):
        return node.get("state"), (node.get("mergeQueueEntry") or {}).get("state") or "QUEUED"
    return node.get("state"), "AUTO_MERGE" if node.get("autoMergeRequest") else None


def ensure_commit(ctx, cwd, head):
    """Fetch the branch when `head` is not here yet (a watch by URL, a push from elsewhere)."""
    if subprocess.run([GIT, "cat-file", "-e", f"{head}^{{commit}}"], cwd=cwd,
                      capture_output=True, timeout=30).returncode != 0:
        fetch_tracking(ctx.branch, cwd)


def changed_paths(ctx, cwd, head, base):
    """Paths the PR changes at `head`, diffed against `base`; None when git cannot list them.

    `base` is the branch the PR targets now, which a retarget moves away from the one `start`
    recorded. A moved file counts at both ends: its old path is a change too."""
    try:
        fetch_tracking(base, cwd)
        ensure_commit(ctx, cwd, head)
        return git("-c", "core.quotePath=false", "diff", "--name-only", "--no-renames",
                   f"origin/{base}...{head}", cwd=cwd).splitlines()
    except (Fail, subprocess.TimeoutExpired):
        return None


def paths_outside(ctx, cwd, head, base, prefixes):
    """Paths the PR changes at `head` that no prefix covers — None when git cannot list them.

    A prefix covers itself (an exact file) and everything under it as a directory. Diffed
    against the exact commit watch saw green, not the PR's current file list, so a push after
    that poll cannot sneak a file outside the prefixes past the check."""
    changed = changed_paths(ctx, cwd, head, base)
    if not changed:
        return None
    roots = [prefix.strip("/") for prefix in prefixes]
    return [p for p in changed if not any(p == r or p.startswith(r + "/") for r in roots)]


# A repo whose merge to its default branch deploys (CI redeploys production on push) says so
# here; its first line names what a merge deploys. --merge-if-only never merges such a repo.
DEPLOY_MARKER = ".agents/deploys-on-merge"


def deploys_on_merge(cwd, base, head):
    """What a merge deploys, per DEPLOY_MARKER at origin/<base> or at the PR head; None without one.

    Read from git, not the working tree: the base is what the merge lands on, and a worktree can
    lag it. Call after changed_paths, which fetches the base."""
    for ref in filter(None, (f"origin/{base}", head)):
        p = subprocess.run([GIT, "show", f"{ref}:{DEPLOY_MARKER}"], cwd=cwd, text=True, capture_output=True,
                           timeout=30)
        if p.returncode == 0:
            return next((line.strip() for line in p.stdout.splitlines() if line.strip()), "a deploy")
    return None


def pr_merged_on_github(root, branch):
    """True/False from `gh pr list --state all`, None when gh cannot answer.

    Counts a merged PR only when its head holds the local branch tip (tip_in_pr_head) and
    refuses when an OPEN PR exists for the same branch name, so reusing a previously merged
    branch name never looks merged.
    """
    try:
        p = subprocess.run(
            [GH, "pr", "list", "--head", branch, "--state", "all", "--json", "state,headRefOid"],
            cwd=root, text=True, capture_output=True, timeout=60,
        )
    except subprocess.TimeoutExpired as e:
        warn(f"gh pr list timed out for {branch}: {e}")
        return None
    if p.returncode:
        warn(f"gh pr list failed for {branch} (rc {p.returncode}): {p.stderr.strip() or p.stdout.strip()}")
        return None
    try:
        prs = json.loads(p.stdout)
    except ValueError as e:
        warn(f"gh pr list returned invalid JSON for {branch}: {e}")
        return None
    if any(pr.get("state") == "OPEN" for pr in prs):
        return False
    return any(pr.get("state") == "MERGED" and tip_in_pr_head(root, branch, pr) for pr in prs)


def only_clean_local_merges(root, branch):
    """True when `branch` was never pushed and every commit on it that origin lacks is a clean
    two-parent merge, so deleting it loses nothing: e.g. a PR branch with the base merged in
    locally for an e2e run. Origin's commits are its branch heads and PR heads (merged PRs'
    included) that this clone has; a hand-resolved conflict or any other commit refuses."""
    try:
        heads = [l.split("\t") for l in git("ls-remote", "origin", "refs/heads/*", "refs/pull/*/head", cwd=root,
                                             timeout=120).splitlines()]
    except (Fail, subprocess.TimeoutExpired) as e:
        warn(f"could not list origin's refs ({e}); not checking {branch} for local-only work")
        return False
    if any(ref == f"refs/heads/{branch}" for _, ref in heads):
        return False  # teardown would delete origin's copy too
    # Only origin's heads that are the branch's own commits or a local ref's tip can hold them. Set
    # arithmetic, not an object lookup per sha: git rescans its packs for each one it lacks, which
    # takes most of a minute on a repo with tens of thousands of PRs.
    local = set(git("rev-list", branch, cwd=root).split()) | set(git("for-each-ref", "--format=%(objectname)",
                                                                     cwd=root).split())
    have = {sha for sha, _ in heads} & local
    # %T %P: the commit's tree, then its parents.
    rows = [r.split() for r in git("log", "--format=%T %P", branch, "--stdin", cwd=root,
                                   input="--not\n" + "\n".join(have) + "\n").splitlines()]
    if any(len(r) != 3 for r in rows):
        return False
    return all(three_way(root, None, *parents) == (tree, []) for tree, *parents in rows)


BACKUPS = "refs/pr-flow-backup"
BACKUP_DAYS = 30


def back_up(root, branch, tips):
    """Keep what a rewrite or a discard drops, `tips` {"local" or "origin": commit}, for BACKUP_DAYS, and drop older
    backups. Returns the refs' common start."""
    now = time.time()
    stamp, oldest = (time.strftime("%Y%m%d-%H%M%S", time.localtime(t)) for t in (now, now - BACKUP_DAYS * 86400))
    for where, commit in tips.items():
        git("update-ref", f"{BACKUPS}/{stamp}/{where}/{branch}", commit, cwd=root)
    for ref in git("for-each-ref", "--format=%(refname)", BACKUPS, cwd=root).split():
        if ref.split("/")[2] < oldest:
            git("update-ref", "-d", ref, cwd=root)
    return f"{BACKUPS}/{stamp}"


def commit_of(root, ref):
    """The commit `ref` names, or None."""
    return git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", cwd=root, check=False) or None


def is_ancestor(root, old, new):
    return subprocess.run([GIT, "merge-base", "--is-ancestor", old, new], cwd=root, capture_output=True,
                          timeout=60).returncode == 0


def three_way(root, base, ours, theirs):
    """(tree, conflicted files) of merging `theirs` into `ours`, without a checkout. `base`: None for the one git finds."""
    p = subprocess.run([GIT, "-c", "core.quotePath=false", "merge-tree", "--write-tree", "--name-only", "--no-messages",
                        *([f"--merge-base={base}"] if base else []), ours, theirs], cwd=root, capture_output=True, text=True, timeout=300)
    if p.returncode not in (0, 1):
        raise Fail(f"git merge-tree failed (rc {p.returncode}): {p.stderr.strip()}")
    tree, *files = p.stdout.split("\n")
    # Git lists no file for some conflicts, such as a new file in a directory that was split in two.
    return tree, [name for name in files if name] or ["a moved or renamed directory"] * p.returncode


TARGETED_Q = ("query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){timelineItems(last:100,"
              "itemTypes:[BASE_REF_CHANGED_EVENT,AUTOMATIC_BASE_CHANGE_SUCCEEDED_EVENT]){nodes{... on BaseRefChangedEvent"
              "{was:previousRefName}... on AutomaticBaseChangeSucceededEvent{was:oldBase}}}}}}")
HELD_Q = ("query($o:String!,$r:String!,$b:String!){repository(owner:$o,name:$r){pullRequests(headRefName:$b,last:20){nodes{"
          "url state baseRefName mergeCommit{oid} isCrossRepository headRefOid "
          "timelineItems(last:100,itemTypes:[HEAD_REF_FORCE_PUSHED_EVENT]){nodes{... on HeadRefForcePushedEvent{beforeCommit{oid}}}}}}}}")


def ends_of(pr):
    """The commits a PR's branch ended in, for a PR of `HELD_Q`: now, and before each force-push."""
    return [pr["headRefOid"], *(e["beforeCommit"]["oid"] for e in pr["timelineItems"]["nodes"])]


def live_base(root, branch):
    """`branch_base`; once that branch is gone from origin, the one that `branch`'s own open PR targets, or else the one that
    the PR of the gone branch merged into. Gone alone proves no merge: it may have been thrown away. A name can be used twice,
    so that PR is the one that holds the commit `branch` was started at."""
    recorded = base = branch_base(root, branch)
    if base == default_base(root) or origin_commit(root, base):
        return base
    name_it = f"name the branch that {branch} belongs on, then run this again: git -C {root} config branch.{branch}.pr-flow-base <branch>"

    def prs_of(head):
        try:
            return graphql(root, HELD_Q, "-F", "o={owner}", "-F", "r={repo}", "-f", f"b={head}")["repository"]["pullRequests"]["nodes"]
        except (Fail, subprocess.TimeoutExpired) as e:
            raise Fail(f"{branch} stands on {base}, which is gone from origin, and GitHub could not be asked where that one merged "
                       f"({e}). Nothing was changed. Try again, or {name_it}") from e

    if own := [p for p in prs_of(branch) if p["state"] == "OPEN" and not p["isCrossRepository"]]:
        base = own[-1]["baseRefName"]   # the newest, as everywhere
        why = f"which {own[-1]['url']} targets"
    else:
        at = (git("log", "-g", "--format=%H", f"refs/heads/{branch}", "--", cwd=root).split() or [None])[-1]   # a rebase keeps it
        while not origin_commit(root, base):
            merged = [p for p in prs_of(base) if p["state"] == "MERGED" and at and any(head_holds(root, end, at) for end in ends_of(p))]
            if len({p["baseRefName"] for p in merged}) != 1:
                known = (" and ".join(f"{p['url']} merged into {p['baseRefName']}" for p in merged) or
                         f"no merged PR of it holds the commit that {branch} was started at, so it may have been thrown away")
                raise Fail(f"{branch} stands on {base}, which is gone from origin: {known}. Nothing was changed; {name_it}")
            base, at = merged[-1]["baseRefName"], (merged[-1]["mergeCommit"] or {}).get("oid")
            why = f"where {merged[-1]['url']} merged"
    warn(f"{recorded} is gone from origin; the base of {branch} is now {base}, {why}")
    fetch_tracking(base, root)
    return base


def held_below(cwd, pr, base):
    """The newest commits, now and before each force-push, of `base` and of every branch that `pr` targeted before it."""
    owner, repo = pr_owner_repo(pr)

    def ask(query, *args):
        return graphql(cwd, query, "-f", f"o={owner}", "-f", f"r={repo}", *args)["repository"]
    held = []
    before = ask(TARGETED_Q, "-F", f"n={pr['number']}")["pullRequest"]["timelineItems"]["nodes"]
    for branch in dict.fromkeys([base, *(e["was"] for e in before)]):
        prs = [p for p in ask(HELD_Q, "-f", f"b={branch}")["pullRequests"]["nodes"] if not p["isCrossRepository"]]
        now = origin_commit(cwd, branch)
        if not (now or prs):
            raise Fail(f"it targeted {branch} before, and nothing tells what that branch held, so it needs a new go")
        held += [*filter(None, [now]), *(end for p in prs for end in ends_of(p))]
    return held


def same_change(cwd, pr, base, agreed, head):
    """Whether the commit `head` changes what `agreed` does and nothing else: `base` was merged in since, or it was rebased. It
    is so when git, merging what `head` has of `base` into `agreed`, gets the very files of `head` and no conflict. The commits
    of a PR below this one count as in `base`: `agreed` holds them, but they are not its change, and they can have landed
    under other ids, without a part that was taken out, or not at all."""
    below = held_below(cwd, pr, base)
    if missing := [c for c in (agreed, head, *below) if not commit_of(cwd, c)]:   # GitHub also serves what a force-push left behind
        git("fetch", "-q", "origin", *missing, cwd=cwd)
    onto = compare(cwd, pr, base, head, ".merge_base_commit.sha").split()[0]
    below += filter(None, [merged_part(cwd, base, agreed, onto)[0]])
    onto = git("-c", "user.name=pr-flow", "-c", "user.email=pr-flow", "commit-tree", f"{onto}^{{tree}}",
               *(x for c in dict.fromkeys([onto, *below]) for x in ("-p", c)), "-m", "the base, with the PRs below in it", cwd=cwd)
    tree, conflicts = three_way(cwd, None, agreed, onto)
    return not conflicts and tree == git("rev-parse", f"{head}^{{tree}}", cwd=cwd)


def write_commit(root, tree, parents, message, env=None, sign=True):
    sign = sign and git("config", "--type=bool", "--get", "commit.gpgsign", cwd=root, check=False) == "true"
    return git("commit-tree", *(["-S"] if sign else []), tree, *(x for p in parents for x in ("-p", p)), "-F", "-",
               cwd=root, input=message + "\n", env=dict(os.environ, **(env or {})))


def copy_commits(root, commits, onto, sign=True):
    """(tip, None), or (tip so far, (commit, its conflicted files)): `git rebase` without a checkout, so that a conflict
    leaves nothing half done. A commit whose change is already there is left out. `sign`: False for a mere check, as a
    signature can ask the user for a touch or a passphrase."""
    tip = onto
    for commit in commits:
        tree, conflicts = three_way(root, f"{commit}^", tip, commit)
        if conflicts:
            return tip, (commit, conflicts)
        if tree != git("rev-parse", f"{tip}^{{tree}}", cwd=root):
            name, email, date, message = git("show", "-s", "--date=raw", "--format=%an%x00%ae%x00%ad%x00%B", commit,
                                             cwd=root).split("\0")
            tip = write_commit(root, tree, [tip], message, {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
                                                            "GIT_AUTHOR_DATE": f"@{date}"}, sign)
    return tip, None


def fork_point(root, tip, tracking, candidates):
    """(where the commits of `tip`'s own start, commits only the user can place). The start is the nearest of its meeting
    points with `candidates`, the commits it may have been built on. Commits after it that were once on origin's branch
    `tracking` and are not in candidates[0] now moved up into this branch, or were replaced there. A replaced commit keeps its
    author, date and subject, unless somebody reworded it."""
    def nearest(commits):
        return min(filter(None, commits), key=lambda m: int(git("rev-list", "--count", f"{m}..{tip}", cwd=root)), default=None)
    start = nearest([git("merge-base", c, tip, cwd=root, check=False) for c in candidates])
    if not start:
        raise Fail(f"{tip[:7]} shares no history with {tracking}")
    once = nearest([start, git("merge-base", "--fork-point", tracking, tip, cwd=root, check=False)])
    def identity(*commits):
        return dict(line.split(" ", 1) for line in git("log", "--format=%H %an %ae %at %s", *commits, cwd=root).splitlines())
    there = set(identity(f"{once}..{candidates[0]}").values()) if once != start else ()
    unclear = [c for c in own_commits(root, candidates[0], once, start) if identity("--no-walk", c)[c] not in there]
    return (start if unclear else once), unclear


def own_commits(root, below, tip, start):
    """The commits of start..tip, oldest first, merges left out, whose change `below` does not have."""
    return git("rev-list", "--reverse", "--topo-order", "--no-merges", "--cherry-pick", "--right-only", f"{below}...{tip}",
               f"^{start}", cwd=root).split()


def needs_rebase(root, base, tip):
    """Whether GitHub's rebase merge (see rebaseable) may refuse `tip` with `base` merged in, and take it once it is
    rebased by hand. GitHub drops empty commits. Not known, and so a yes: what it makes of a commit whose change the
    base has, as after the PR below landed, and whether merge commits count towards the 100 that it takes."""
    def count(new):
        return int(git("rev-list", "--count", f"{base}..{new}", cwd=root))
    own = [c for c in git("rev-list", "--reverse", "--topo-order", "--no-merges", f"{base}..{tip}", cwd=root).split()
           if len({*git("rev-parse", f"{c}^{{tree}}", f"{c}^^{{tree}}", cwd=root).split()}) > 1]
    if len(own) > 100:
        return False   # a rebase leaves as many
    if count(tip) + (not is_ancestor(root, base, tip)) > 100:
        return True
    new, _ = copy_commits(root, own, base, sign=False)   # after a conflict it holds fewer commits
    return (count(new) != len(own)
            or three_way(root, None, tip, base) != (git("rev-parse", f"{new}^{{tree}}", cwd=root), []))


def rebase_helps(cwd, pr, base):
    """`needs_rebase` for `pr` as it is on GitHub; no when that cannot be checked here."""
    try:
        onto = origin_commit(cwd, base)
        git("fetch", "-q", "origin", onto, pr["headRefOid"], cwd=cwd)
        return needs_rebase(cwd, onto, pr["headRefOid"])
    except (Fail, subprocess.TimeoutExpired) as e:
        warn(f"could not check here whether a rebase by hand would help ({e})")
        return False


def named(root, commits):
    return "; ".join(git("log", "--no-walk=unsorted", "--format=%h %s", *commits, cwd=root).splitlines()) if commits else ""


def hand_made_merges(root, below, tip, start):
    """The merge commits of start..tip that hold more than git's own merge of their parents: a rebase drops that."""
    rows = [r.split() for r in git("log", "--merges", "--format=%h %T %P", f"{start}..{tip}", f"^{below}", cwd=root).splitlines()]
    return [sha for sha, tree, *parents in rows if len(parents) != 2 or three_way(root, None, *parents) != (tree, [])]


def busy_checkout(root, branch):
    """(where `branch` is checked out, the main checkout included, or None; why it cannot be moved or deleted there now)."""
    common = Path(git("rev-parse", "--path-format=absolute", "--git-common-dir", cwd=root))
    for d in (common, *common.glob("worktrees/*")):
        for rebase in ("rebase-merge", "rebase-apply"):
            head = d / rebase / "head-name"   # git lists a worktree in a rebase as on no branch
            if head.is_file() and head.read_text().strip() == f"refs/heads/{branch}":
                where = root if d == common else (d / (d / "gitdir").read_text().strip()).resolve().parent
                return where, f"{where} is in the middle of a rebase of {branch}: finish it, or git rebase --abort"
    where = next((path for path, b in worktrees(root) if b == branch), None)
    if where is not None and not os.path.isdir(where):
        return where, other_side(root, branch, where) or (
            f"{branch} is checked out in {where}, a folder that is gone from here; if it was deleted: git -C {root} worktree remove {where}")
    return where, None


@dataclass
class Layer:
    """One branch `sync` brings up to date, on `parent`, the layer below it, or on the base."""
    branch: str
    parent: "Layer | None"
    url: str
    origin: "str | None" = None   # its commit on origin; None when it was never pushed
    local: "str | None" = None
    source: str = ""              # the newer of the two
    new: str = ""

    def read(self, root):
        self.local = commit_of(root, f"refs/heads/{self.branch}")
        self.origin = commit_of(root, f"refs/remotes/origin/{self.branch}") if self.origin else None
        self.source = self.new = self.local or self.origin
        if not (self.local and self.origin) or is_ancestor(root, self.origin, self.local):
            return
        if is_ancestor(root, self.local, self.origin):
            self.source = self.new = self.origin
        elif self.origin not in git("log", "-g", "--format=%H", f"refs/heads/{self.branch}", "--", cwd=root).split():
            # A branch that never held origin's commit was not rewritten here: origin has somebody's work it lacks.
            raise Fail(f"{self.branch} and origin/{self.branch} each have commits the other lacks; nothing was changed. "
                       "Bring them together first")

    def replaced(self, root):
        """{"local" or "origin": commit} for each of its two commits that `new` does not contain."""
        both = {"origin": self.origin, "local": self.local if self.local != self.origin else None}
        return {where: c for where, c in both.items() if c and not is_ancestor(root, c, self.new)}


def stack_above(cwd, branch):
    """(this branch's open PR or None, the open PRs stacked on it, each after the one below it)."""
    rows = json.loads(gh("pr", "list", "--state", "open", "--limit", "1000", "--json",
                         "number,url,headRefName,baseRefName,isCrossRepository,author", cwd=cwd))
    own = next((r for r in rows if r["headRefName"] == branch and not r["isCrossRepository"]), None)
    above, todo = [], [branch]
    while todo:
        on = [r for r in rows if r["baseRefName"] == todo[0] and r not in above and r is not own]
        above += on
        todo = todo[1:] + [r["headRefName"] for r in on if carries_a_stack(cwd, r)]
    return own, above


def cmd_sync(a):
    ctx = repo_ctx(Path.cwd())
    root, branch = ctx.main_root, named_branch(ctx, a.branch)
    os.chdir(root)
    if branch == "HEAD" or protected(root, branch):
        raise Fail(f"{branch} is not a PR's branch; name the one to bring up to date: pr-flow sync <branch>")
    own, above = stack_above(root, branch)
    base = own["baseRefName"] if own else live_base(root, branch)
    first = Layer(branch, None, own["url"] if own else branch, origin_commit(root, branch))
    if not (first.origin or has_branch(root, branch)):
        raise Fail(f"there is no branch {branch}, here or on origin")
    layers, me = {branch: first}, above and gh("api", "user", "--jq", ".login", cwd=root)
    for r in above:
        # Somebody else's branch, a fork's or a long-lived one is not this command's to rebase; nor is what stands on it.
        if r["baseRefName"] in layers and carries_a_stack(root, r) and (r.get("author") or {}).get("login") == me:
            layers[r["headRefName"]] = Layer(r["headRefName"], layers[r["baseRefName"]], r["url"], "?")
        else:
            warn(f"left alone: {r['url']} (by {(r.get('author') or {}).get('login', 'ghost')}) is stacked on "
                 f"{r['baseRefName']} and will need a rebase of its own")
    layers = list(layers.values())
    git("fetch", "-q", "origin", *(f"+refs/heads/{b}:refs/remotes/origin/{b}" for b in
                                   [base, *(x.branch for x in layers if x.origin)]), cwd=root)
    onto = commit_of(root, f"refs/remotes/origin/{base}")
    for x in layers:
        x.read(root)

    stop = None   # (layer, why, what to do in its worktree)
    why = "" if a.rebase else why_rewrite(root, branch, base)
    merges = not (a.rebase or why)
    methods = known_methods(root, base, own)
    for x in layers:
        below = x.parent.new if x.parent else onto
        below_name = x.parent.branch if x.parent else base
        # Up to date is not enough for `--rebase` where the branch then still cannot land.
        if is_ancestor(root, below, x.source) and not (
                a.rebase and not x.parent and methods == ["rebase"] and needs_rebase(root, below, x.source)):
            continue
        merged, reverted = None, False
        if not x.parent and (not merges or methods[:1] == ["rebase"]):
            merged, reverted = merged_part(root, base, x.source, onto)
        if merges:
            tree, conflicts = three_way(root, None, x.source, below)
            if merged:
                merges, why = False, HOLDS_MERGED
            elif methods == ["rebase"] and needs_rebase(root, below, x.source):
                merges, why = False, ONLY_REBASE
            elif conflicts:
                stop = x, f"conflicts in {', '.join(conflicts)}", f"git merge origin/{base}, resolve, commit, push"
                break
            else:
                x.new = write_commit(root, tree, [x.source, below], f"Merge branch '{base}' into {branch}")
                continue
        if merged and not reverted:
            print(f"left out, a merged PR has them: {named(root, own_commits(root, onto, merged, onto)) or merged[:7]}")
        built_on = [below, *(c for c in ((x.parent.origin, x.parent.source) if x.parent else (merged,)) if c and not reverted)]
        fork, unclear = fork_point(root, x.source, f"refs/remotes/origin/{below_name}", built_on)
        ask = f"it holds commits that were on {below_name} and are not there now: %s. Do they belong to this PR?"
        if reverted and (unclear := own_commits(root, fork, merged, fork)):   # all: the base's copies are undone
            ask = f"it holds commits of a merged PR whose change is not in {base} now, as after a revert: %s. Should it bring them back?"
        again = f"then pr-flow -C {root} sync {branch} --rebase"
        if unclear:
            stop = x, ask % named(root, unclear), (f"git rebase --onto {below[:12]} {fork[:12]} keeps them, "
                                                       f"git rebase --onto {below[:12]} {unclear[-1][:12]} leaves them out; {again}")
            break
        new, conflict = copy_commits(root, own_commits(root, below, x.source, fork), below)
        by_hand = f"git rebase --onto {below[:12]} {fork[:12]}, resolve, {again}"
        if by_hand_too := hand_made_merges(root, below, x.source, fork):
            by_hand = (f"git rebase --onto {below[:12]} {fork[:12]}, resolve, put back what these merges changed by hand, since a "
                       f"rebase drops it ({', '.join(f'git show --remerge-diff {sha}' for sha in by_hand_too)}), commit, {again}")
        if conflict:
            stop = x, f"{conflict[0][:7]} conflicts in {', '.join(conflict[1])}", by_hand
            break
        # The same change merged in one go must give the same files.
        whole, conflicts = three_way(root, fork, below, x.source)
        if by_hand_too if conflicts else whole != git("rev-parse", f"{new}^{{tree}}", cwd=root):
            stop = x, "a rebase would lose a change", by_hand
            break
        if new == below:
            stop = x, f"every change of it is in {below_name} already: nothing of its own is left", None
            break
        x.new = new

    moved = layers[:layers.index(stop[0])] if stop else layers
    moved = [x for x in moved if {x.origin, x.local} - {None, x.new}]
    rewritten = [x for x in moved if x.replaced(root)]
    if rewritten and not a.rebase:
        raise Fail(f"this rewrites commits ({why or 'they were rebased here'}), nothing was changed. Once the user says go "
                   f"to a rebase and force-push of {', '.join(x.url for x in rewritten)}: pr-flow -C {root} sync {branch} --rebase")
    push = [x for x in moved if x.origin and x.new != x.origin]
    push_from = worktree_for_branch(root, branch) or root   # a pre-push hook runs there
    if push and not os.path.isdir(push_from):
        raise Fail(f"{busy_checkout(root, branch)[1]}; nothing was changed")
    checkouts = {}
    for x in moved:
        if x.local not in (None, x.new):
            wt, busy = busy_checkout(root, x.branch)
            if busy:
                raise Fail(f"{busy}; nothing was changed")
            if wt and git("status", "--porcelain", "--untracked-files=no", "--ignore-submodules", cwd=wt):
                raise Fail(f"{wt} has uncommitted changes on {x.branch}, which this would move; nothing was changed. Commit them first")
            if wt:
                try:
                    git("read-tree", "-n", "-m", "-u", x.local, x.new, cwd=wt)
                except Fail as e:
                    raise Fail(f"{wt} cannot move to the new commits, nothing was changed: {str(e).split('): ', 1)[-1]}") from e
            checkouts[x.branch] = wt
        if x.origin and x.source != x.origin and (hits := private_name_hits(base, x.branch, "", root, x.new)) and is_public(root):
            raise Fail(f"this repo is public and {x.branch} would publish names listed in {PRIVATE_WORDS}; nothing was changed:\n  "
                       + "\n  ".join(hits))
    kept = ""
    for x in rewritten:
        kept = back_up(root, x.branch, x.replaced(root))
    if push:
        # All or nothing, and only over the commits that were read above.
        git("push", "-q", "--atomic", *(f"--force-with-lease=refs/heads/{x.branch}:{x.origin}" for x in push), "origin",
            *(f"{x.new}:refs/heads/{x.branch}" for x in push), cwd=push_from)
    left_behind = []
    for x in moved:
        print(f"{x.url}: {(x.local if x.origin in (None, x.new) else x.origin)[:7]} -> {x.new[:7]} on {x.parent.branch if x.parent else 'origin/' + base}")
        if x.branch not in checkouts:
            continue
        wt = checkouts[x.branch]
        try:
            if wt is None:
                git("update-ref", f"refs/heads/{x.branch}", x.new, x.local, cwd=root)
            elif x.local == (now := commit_of(wt, "HEAD")):
                git("reset", "-q", "--keep", x.new, cwd=wt)
                if re.search("^:[0-7]+ 160000 ", git("diff", "--raw", x.local, x.new, cwd=root), re.M):
                    print(f"it moved a submodule; before you commit there: git -C {wt} submodule update")
            else:
                raise Fail(f"it moved to {now[:7]} meanwhile")
        except (Fail, _Gone) as e:
            left_behind.append(f"{x.branch} ({e}). In {wt or 'a worktree of it'}: git rebase --onto {x.new[:12]} {x.local[:12]}")
    if kept:
        print(f"the commits before this are kept for {BACKUP_DAYS} days: git for-each-ref {kept}")
    if stop:
        x, what, by_hand = stop
        wt, busy = busy_checkout(root, x.branch)
        if by_hand and x.local not in (None, x.source):
            by_hand = f"git merge --ff-only origin/{x.branch}, {by_hand}"
        make = f"pr-flow -C {root} start --pr {x.url}"
        if x.local and not wt:   # `start` takes no branch that exists here without a worktree
            make = (f"git -C {root} branch -D {x.branch}, {make}" if x.origin and is_ancestor(root, x.local, x.origin)
                    else f"push {x.branch} first: it has commits origin lacks; then git branch -D it here and {make}")
        where = ""
        if by_hand:
            where = busy if wt and not os.path.isdir(wt) else f"In {wt or f'a worktree ({make})'}: {by_hand}"
        if why and by_hand:
            print(f"only a rebase and a force-push bring it up to date ({why}): do that once the user says go")
        left = [y.url for y in layers[layers.index(x) + 1:]]
        print(f"{x.url}: {what}. {where}".rstrip() + (f"\nnot reached: {', '.join(left)}" if left else ""))
    if left_behind:
        raise Fail("pushed, but these local branches still hold the old commits:\n  " + "\n  ".join(left_behind))
    if stop:
        return done("sync", "conflict", x.url)
    return done("sync", "ok", "pushed; watch each PR again" if push else "moved here; nothing to push" if moved else "already up to date")


def merged_part(root, base, tip, onto):
    """(the newest commit of `tip` that a PR merged into `base` holds, or None; whether that PR's change is gone from the base). A squash or rebase merge leaves such commits
    out of the base, so without this they would count as this branch's own. The PR may have got more commits since."""
    heads = [p["headRefOid"] for p in json.loads(gh("pr", "list", "--state", "merged", "--base", base, "--limit", "100", "--json",
                                                    "headRefOid", cwd=root))]
    # Without the variable, a clone that has only a part of the repo would fetch each of these, one by one.
    known = git("cat-file", "--batch-check", cwd=root, input="\n".join(heads) + "\n", env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})
    here = [line.split()[0] for line in known.splitlines()
            if line.endswith(tuple("0123456789")) and " commit " in line]
    own = git("rev-list", "--topo-order", f"{onto}..{tip}", cwd=root).split()
    rest = set(git("rev-list", "--stdin", cwd=root, input="\n".join([tip, f"^{onto}", *(f"^{h}" for h in here)]) + "\n").split())
    found = next((c for c in own if c not in rest), None)
    if not found:
        return None, False
    tree, conflicts = three_way(root, None, onto, next(h for h in here if is_ancestor(root, found, h)))
    if not conflicts and tree != git("rev-parse", f"{onto}^{{tree}}", cwd=root):
        return found, True
    return found, False


def back_up_discarded(root, branch, wt):
    """Backup refs of a branch about to be thrown away: its commits, origin's, and the files in its worktree as they are on
    disk. Returns origin's commit, None when it has no such branch. Refuses what a backup here cannot hold."""
    where, busy = busy_checkout(root, branch)
    if where == root or (busy and where.is_dir()):
        raise Fail(f"{busy or f'{branch} is checked out in the main checkout {root}: check out another one there'}; nothing was deleted")
    origin = origin_commit(root, branch)
    tips = {"local": commit_of(root, f"refs/heads/{branch}")}
    if wt is not None and wt.is_dir():
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, GIT_INDEX_FILE=f"{tmp}/index")
            shutil.copy(git("rev-parse", "--path-format=absolute", "--git-path", "index", cwd=wt), env["GIT_INDEX_FILE"])
            git("add", "-A", "--", ".", NOT_WORK, cwd=wt, env=env)
            for entry in git("ls-files", "-s", "-z", cwd=wt, env=env).split("\0"):
                if entry.startswith("160000 ") and (wt / (inner := entry.split("\t")[1]) / ".git").exists():
                    # A repository inside this one: git keeps only the number of its commit.
                    if (git("status", "--porcelain", cwd=wt / inner) or
                            git("log", "--format=%h", "HEAD", "--branches", "--glob=refs/stash*", "--not", "--remotes", cwd=wt / inner)):
                        raise Fail(f"{wt / inner} is a repository of its own with work that is on no remote, which the backup "
                                   "cannot hold; nothing was deleted. Push it or move it out first")
            tree = git("write-tree", cwd=wt, env=env)
        if tree != git("rev-parse", f"{tips['local']}^{{tree}}", cwd=root):
            tips["local"] = write_commit(root, tree, [tips["local"]], f"Uncommitted work in {wt}")
    if origin:
        fetch_tracking(branch, root)
        tips["origin"] = origin = commit_of(root, f"refs/remotes/origin/{branch}")
    kept = back_up(root, branch, tips)
    print(f"kept for {BACKUP_DAYS} days, gitignored files excepted: {kept}/local/{branch}"
          f" (bring it back: git branch {branch} {kept}/local/{branch})")
    return origin


def my_pr(root, branch):
    """Whether a PR of this user's has `branch` as its head: only then is origin's copy theirs to delete."""
    try:
        me = gh("api", "user", "--jq", ".login", cwd=root)
        prs = json.loads(gh("pr", "list", "--head", branch, "--state", "all", "--json", "author,isCrossRepository", cwd=root))
    except (Fail, ValueError, subprocess.TimeoutExpired) as e:
        warn(f"could not tell whose PR {branch} is ({e})")
        return False
    return any((p.get("author") or {}).get("login") == me and not p["isCrossRepository"] for p in prs)


def host_path(wt, root):
    """The host path of `wt` when pr-flow runs inside the dev container of the checkout at `root`.

    devc labels a container with its host folder, so a container path matches nothing. The
    container learns its host folder only from LOCAL_WORKSPACE_FOLDER (set from
    ${localWorkspaceFolder} in devcontainer.json); the basename check keeps a container whose
    checkout is somewhere else (a worktree's, whose main root is not mounted) from mapping."""
    local = os.environ.get("LOCAL_WORKSPACE_FOLDER")
    if not local or Path(local).name != root.name or not wt.is_relative_to(root):
        return wt
    return Path(local) / wt.relative_to(root)


def devc_down(wt):
    # Nothing else removes a worktree's dev container, image and volumes once the worktree is
    # gone, so reclaim them here when devc is installed. Best effort: never blocks teardown.
    devc = shutil.which(DEVC)
    if devc is None:
        return
    # Its own session, so a timeout kills devc's docker children too: killing devc alone
    # leaves them running, and their open stdout keeps communicate() waiting on the pipe.
    try:
        p = subprocess.Popen([devc, "down", str(wt)], text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, start_new_session=True)
    except OSError as e:
        warn(f"devc down {wt} failed ({e}); continuing")
        return
    try:
        out, err = p.communicate(timeout=DEVC_DOWN_TIMEOUT)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.communicate()
        warn(f"devc down {wt} timed out after {DEVC_DOWN_TIMEOUT:g}s (is the docker daemon wedged?); "
             "killed it and its docker calls; continuing")
        return
    if out.strip():
        print(out.strip())
    if p.returncode:
        warn(f"devc down {wt} failed (rc {p.returncode}): {err.strip()}; continuing")


def an_agents(pid):
    """Whether an agent's command started this process, by a variable of its harness. Only Linux shows
    that; on macOS nothing speaks against it."""
    try:
        env = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return any(var.startswith((b"CLAUDECODE=", b"PI_SESSION_ID=", b"DSH_SESSION_ID=")) for var in env)


# Started by an agent or not, an editor holds the user's own windows, of other projects too.
EDITORS = re.compile(r"\.app/Contents/|^(\S*/)?(code|code-insiders|codium|cursor|windsurf|zed|zed-editor)( |$)")


def stop_worktree_procs(wt):
    # A dev server or watcher started from the worktree and detached from its shell (parent pid
    # 1) outlives the worktree, holding its ports, with nothing left to find it by. Stop each such
    # tree. A process with a live parent (an editor, a terminal) belongs to someone; an editor
    # opened on the worktree can have parent pid 1 too, so it is spared by name.
    try:
        out = subprocess.run(["ps", "-axww", "-o", "pid=,ppid=,command="],
                             capture_output=True, text=True, timeout=10).stdout
    except (OSError, subprocess.TimeoutExpired):
        return
    procs, children = {}, {}
    for line in out.splitlines():
        f = line.split(None, 2)
        if len(f) == 3:
            pid, ppid = int(f[0]), int(f[1])
            procs[pid] = (ppid, f[2])
            children.setdefault(ppid, []).append(pid)
    # git and ps may spell the path differently (/var vs /private/var on macOS).
    here = re.compile("|".join(re.escape(n) for n in {str(wt), os.path.realpath(wt)}) + r"(?![\w.-])")
    # Never this process or what launched it: `timeout 3600 pr-flow -C <worktree> watch --merge`,
    # detached, names the worktree and has parent pid 1 too.
    own, p = set(), os.getpid()
    while p in procs and p not in own:
        own.add(p)
        p = procs[p][0]
    # A Linux desktop gives them to the user's systemd and not to pid 1. After an update of systemd its
    # command goes on with ` --deserialize=22`.
    adopts = {1, *(pid for pid, (_, cmd) in procs.items() if re.match(r"(\S*/)?systemd --user( |$)", cmd))}
    tops = [pid for pid, (ppid, cmd) in procs.items() if ppid in adopts and pid != os.getpid() and pid not in own
            and here.search(cmd) and not EDITORS.search(cmd) and an_agents(pid)]
    if not tops:
        return
    tree = []
    for pid in tops:
        warn(f"stopping {pid} (still running from {wt}): {procs[pid][1][:120]}")
        stack = [pid]
        while stack:
            p = stack.pop()
            tree.append(p)
            stack += children.get(p, [])
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid in tree:
            try:
                os.kill(pid, sig)
            except (ProcessLookupError, PermissionError):
                pass
        deadline = time.monotonic() + 5
        while (tree := [p for p in tree if alive(p)]) and time.monotonic() < deadline:
            time.sleep(0.2)
        if not tree:
            return


def container_using(wt):
    """The name of a running container that mounts `wt` or a folder in it, or None. Removing the worktree
    would take the files from under it (a shared stack started from this checkout)."""
    docker = shutil.which(DOCKER)
    if docker is None:
        return None
    try:
        ids = sh(docker, "ps", "-q", timeout=15).split()
        # check=False: a container that ended since `ps` fails the call, which still prints the others.
        rows = sh(docker, "inspect", "--format", "{{.Name}}{{range .Mounts}}\t{{.Source}}{{end}}", *ids,
                  timeout=15, check=False).splitlines() if ids else []
    except (Fail, subprocess.TimeoutExpired) as e:
        warn(f"could not ask docker what mounts {wt} ({e}); continuing")
        return None
    for name, *sources in (row.split("\t") for row in rows):
        # Docker Desktop may show a host path under /host_mnt.
        if any(Path(src.removeprefix("/host_mnt")).is_relative_to(wt) for src in sources):
            return name.lstrip("/")
    return None


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def teardown(ctx, branch, dry_run=False, already_merged=False, discard=False):
    if protected(ctx.main_root, branch):
        raise Fail(f"{branch} is protected; outside the worktree, name the branch: pr-flow teardown <branch>")
    root = ctx.main_root
    thrown_away = f"once the user says to throw the work away: {teardown_command(ctx, branch)} --discard"
    wt = worktree_for_branch(root, branch)
    if wt is None and not has_branch(root, branch):
        # `watch --merge` tears down on merge, so a teardown after it finds nothing; with no
        # local branch there is nothing to prove merged, and nothing here to delete.
        if pushed_head(root, branch):
            raise Fail(f"no local branch {branch}, but origin still has it; nothing here proves it merged, "
                       "so it is left alone")
        warn(f"no local branch or worktree for {branch}, nor on origin; already torn down")
        return
    if wt is not None and (there := other_side(root, branch, wt)):
        raise Fail(there)   # the record and the branch would go, and the folder stay behind with its uncommitted work
    if wt is not None and wt.is_dir():
        dirty = git("status", "--porcelain", "--", ".", NOT_WORK, cwd=wt)
        if dirty and not discard:
            raise Fail(f"worktree {wt} is dirty; commit first, or {thrown_away}:\n{dirty}")
    if not (already_merged or discard):
        base = branch_base(root, branch)
        try:
            fetch_tracking(base, root)
        except Fail:
            # A stacked base that merged has usually been deleted on origin; its commits are now on
            # the default branch, so prove the merge there. A real fetch failure fails this too.
            default = default_base(root)
            if base == default:
                raise
            warn(f"base {base} is gone from origin (merged and deleted?); checking against {default}")
            base = default
            fetch_tracking(base, root)
        merged = is_ancestor(root, branch, f"origin/{base}")
        # A squash or rebase merge lands the change as new commits, so the branch head is never an
        # ancestor of the base; GitHub's own merged state is the proof then.
        if not merged and not pr_merged_on_github(root, branch) and not only_clean_local_merges(root, branch):
            raise Fail(f"branch {branch} is not merged into origin/{base} and GitHub has no merged PR for it; "
                       f"refusing to delete it; {thrown_away}")
    if dry_run:
        print(f"would remove {wt}, delete {branch} locally and delete origin/{branch}")
        return
    lease = ()
    if discard:   # first, since it refuses what it cannot keep
        origin = back_up_discarded(root, branch, wt)
        lease = (f"--force-with-lease=refs/heads/{branch}:{origin or ''}",)   # delete only what the backup holds
    if wt is not None:
        devc_down(host_path(wt, root))
        if user := container_using(host_path(wt, root)):
            raise Fail(f"the running container {user} mounts {wt}; kept the worktree and the branch. Once nothing "
                       f"uses it: {teardown_command(ctx, branch)}")
        stop_worktree_procs(wt)
    if wt is not None:
        git("worktree", "remove", "--force", wt, cwd=root)
    git("branch", "-D", branch, cwd=root)
    above = stacked_on(root, branch)
    if above:
        # GitHub closes a PR whose base branch is deleted by a push, so the stack decides when.
        warn(f"kept origin/{branch}: {len(above)} open PR(s) are based on it ({', '.join(above)}) and deleting "
             f"it would close them. Retarget each (gh pr edit <url> --base {branch_base(root, branch)}), "
             f"then: git push origin --delete {branch}")
    elif discard and not my_pr(root, branch):
        if pushed_head(root, branch):
            warn(f"kept origin/{branch}: no PR of yours has it, so it may be somebody's; if it is yours: "
                 f"git push origin --delete {branch}")
    else:
        try:
            p = subprocess.run([GIT, "push", "-q", *lease, "origin", "--delete", branch], cwd=root, capture_output=True,
                               text=True, timeout=120, env=dict(os.environ, LC_ALL="C"))
            # Already deleted (GitHub's delete-on-merge) is the usual case and needs no line.
            if p.returncode and "remote ref does not exist" not in p.stderr:
                reason = (p.stderr.strip().splitlines() or ["no reason given"])[-1]
                warn(f"could not delete remote branch {branch} ({reason}); continuing")
        except subprocess.TimeoutExpired:
            warn(f"remote branch {branch} delete timed out; continuing")
    # No `git worktree prune`: `remove` already dropped this record, and a global prune deletes
    # every worktree whose path this process cannot see (a devcontainer's, seen from the host).
    try:
        state_path(ctx, branch).unlink()
    except OSError:
        pass


def _ordinal(n):
    words = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth",
             7: "seventh", 8: "eighth", 9: "ninth", 10: "tenth"}
    if n in words:
        return words[n]
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


EVENT_SETTLE = 3    # seconds from an event to the read: events come in groups, and after a push the PR lists no check at first
QUIET_POLL = 180    # seconds between reads while an event will tell: a failed job sends none until its whole run has ended


class Events:
    """`gh event listen` on the watched PR. That it attached, an event, and the loss of the stream are each a reason to read
    the PR now, never news about the PR. While it is not attached (`on`), `watch` polls at its usual interval."""
    child, on = None, False
    # Always the same types: GitHub keeps one subscription per PR and set for 24 hours, and an account gets 100.
    TYPES = [f"com.github.pull_request.{kind}.v1" for kind in ("check_suite.status.changed", "head.changed", "merge_conflict", "state.changed")]
    REVIEW = "com.github.pull_request.review.submitted.v1"

    def __init__(self, reviews):
        # A review sends an event for each of its comments, so only a wait for an approval asks for them.
        self.types = ",".join(self.TYPES + [self.REVIEW] * reviews)

    def __enter__(self):
        # By default SIGTERM and SIGHUP end this process at once and leave the child running.
        self.signals = {s: was for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
                        if (was := signal.getsignal(s)) in (signal.SIG_DFL, signal.default_int_handler)}
        for s in self.signals:
            signal.signal(s, self.end)
        return self

    def end(self, signum, _):
        """Ends this process on the spot. An exception could get lost, in a `__del__`, and the watch would go on and merge;
        or leave a lock of `subprocess` taken, and the watch would wait for it for ever."""
        if self.child:
            self.child.kill()
        signal.signal(signum, signal.SIG_DFL)
        signal.raise_signal(signum)
        os._exit(128 + signum)   # the first process of a container does not end by a signal

    def stop(self, *_):
        if self.child:
            self.child.kill()
            self.child.wait()
        for s, was in self.signals.items():
            signal.signal(s, was)

    __exit__ = stop

    def pause(self, seconds, url, cwd, left):
        """Sleep for `seconds`, or until there is a reason to read the PR. The child ends by itself once the watch's `left`
        seconds are over, for the one case nothing here can handle: a SIGKILL of this process."""
        if url and not self.child:
            self.child = subprocess.Popen(
                [GH, "event", "listen", "--follow", "--timeout", f"{left + 1:.0f}", "--resource", url, "--event", self.types],
                cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        end = time.monotonic() + seconds
        while (rest := end - time.monotonic()) > 0:
            if not self.child or self.child.returncode is not None:
                return time.sleep(rest)
            if not select.select([self.child.stdout], [], [], rest)[0]:
                return
            time.sleep(EVENT_SETTLE * SLEEP_SCALE)
            said = os.read(self.child.stdout.fileno(), 65536).decode(errors="replace").strip()
            was, self.on = self.on, any(line.startswith(("{", "Listening for events")) for line in said.splitlines())
            if not said or self.child.poll() is not None:
                self.on = False
                self.child.kill()   # it closed its output, so it is ending
                self.child.wait()
                warn(f"no events from GitHub, polling instead: gh event listen ended ({' '.join(said.split())[:200]})")
            if was or self.on:
                return

    def give_back(self, url, cwd):
        """Delete the subscriptions that watches made for a PR that is over. `gh event listen` leaves its own behind however it
        ends, and with 100 of them no new PR gets events. While a PR is open its next watch uses the same one."""
        with contextlib.suppress(Fail, subprocess.TimeoutExpired, ValueError):   # they end by themselves after 24 hours
            for sub in json.loads(gh("event", "subscription", "list", "--limit", "100", "--json", "id,resourceUrl,eventTypes",
                                     cwd=cwd, timeout=15)):
                if sub["resourceUrl"] == url and set(sub["eventTypes"]) - {self.REVIEW} == set(self.TYPES):
                    gh("event", "subscription", "delete", sub["id"], cwd=cwd, timeout=15)


def cmd_watch(a):
    with Events(reviews=a.await_approval) as events:
        return watch(a, events)


def watch(a, events):
    cwd = Path.cwd()
    ctx = repo_ctx(cwd)
    if not a.pr and (protected(ctx.main_root, ctx.branch) or ctx.branch == "HEAD"):
        raise Fail(f"{ctx.branch} has no PR to watch; name the PR (pr-flow watch <number>) or watch a worktree's:\n"
                   + worktree_commands(ctx.main_root, "watch"))
    if a.await_approval and not (a.merge or a.merge_if_only):
        raise Fail("--await-approval says when to merge, so it needs --merge (or --merge-if-only)")
    if a.head and not (a.merge and re.fullmatch("[0-9a-f]{7,40}", a.head)):
        raise Fail("--head takes the commit (7 to 40 hex digits) that --merge may merge")
    if (a.into or a.with_prs) and not (a.merge or a.merge_if_only):
        raise Fail("--into and --with say what a merge may do, so they need --merge (or --merge-if-only)")
    if a.timeout is None:
        a.timeout = 86400 if a.await_approval else 3600
    deadline = time.time() + a.timeout
    awaiting = False
    into = a.into   # the one branch this may merge into; None when it does not merge
    interval, last_head, pr, verdict = a.interval, None, {}, None
    threads = {"n": 0, "outdated": 0}
    consecutive_fails = 0
    no_checks_since = None

    @functools.cache
    def workflow_on(head, base):  # it fetches, so once per head rather than once per poll
        return ci_workflow(ctx, cwd, head, base)

    @functools.cache
    def agreed(head, base):   # it asks GitHub, so once per head too
        """Whether the yes for the --head commit covers `head`."""
        if head.startswith(a.head):
            return True
        try:
            same = same_change(cwd, pr, base, a.head, head)
        except (Fail, subprocess.TimeoutExpired) as e:
            raise Fail(f"{pr['url']} is at {head[:12]}, which could not be compared with the approved {a.head} ({e}); not merged. "
                       "Give --head the whole id of the commit, or run this again") from e
        if same:
            print(f"{head[:12]} makes the same change as the approved {a.head}, so the approval holds for it")
        return same

    stale_since = None
    grace_expired = False
    required, required_read, unknown_polls = None, False, 0
    fail_since, faults, told = None, {}, set()
    seen_runs, runs_read = [], None   # of this poll; the last head whose runs could be read
    rerunning = {}   # {run: its attempt before the rerun}

    def hold_failure(base, owner, repo):
        """Whether to keep polling a head with a failed check: until the others finish, for FAIL_SETTLE at most;
        and when every failure is GitHub's own, until each failed run was rerun, once, and reports."""
        nonlocal fail_since
        failed, running = split_checks(pr)
        now = time.time()
        if not failed:   # a run failed; its check may be in the next snapshot, or a newer run on its way
            return now - fail_since < FAIL_SETTLE * SLEEP_SCALE
        for c in failed:
            if (url := c.get("detailsUrl")) not in faults:
                faults[url] = github_fault(cwd, c, owner, repo)
        kinds = {faults[c.get("detailsUrl")] for c in failed}
        if None in kinds:
            return bool(running) and now - fail_since < FAIL_SETTLE * SLEEP_SCALE
        st = load_state(ctx, ctx.branch, pr.get("number"))
        runs = {run_id(c) for c in failed}
        at = fail_since + max(RERUN_WAIT[k] for k in kinds) * SLEEP_SCALE
        if runs & set(st.get("reran", [])) or at >= deadline:
            return False
        if now < at or runs & {run_id(c) for c in running}:   # GitHub reruns only a run that has ended
            if not runs <= told:
                warn(f"{', '.join(str(check_name(c)) for c in failed)} failed on a GitHub {'/'.join(sorted(kinds))}, not on "
                     f"the change; rerunning it once in {max(0, at - now) / 60:.0f} min, when its run has ended")
                told.update(runs)
            return True
        save_state(ctx, ctx.branch, {**st, "reran": [*st.get("reran", []), *runs]})
        for run in runs:
            try:
                before, _ = run_attempt(cwd, run, owner, repo)
                gh("run", "rerun", str(run), "--failed", "-R", f"{owner}/{repo}", cwd=cwd)
                rerunning[run] = before
            except (Fail, subprocess.TimeoutExpired) as e:
                warn(f"could not rerun {run}: {e}")
                return False
        print(f"reran {', '.join(str(check_name(c)) for c in failed)} once: a GitHub {'/'.join(sorted(kinds))} failed it, not the change", flush=True)
        fail_since = None
        return True

    def queue_reruns(owner, repo):
        """Show every check of a rerun run as queued until the run ends: a job skipped because the failed one failed
        runs again too, and its old skip reads as passed until GitHub lists the new job."""
        for c in pr.get("statusCheckRollup") or []:
            if run_id(c) in rerunning:
                c.update(status="QUEUED", conclusion="", held=True)
        for run, before in list(rerunning.items()):
            try:
                attempt, ended = run_attempt(cwd, run, owner, repo)
            except (Fail, subprocess.TimeoutExpired):
                continue
            if ended and attempt > before:
                del rerunning[run]   # from the next poll on, whose snapshot is newer than the end of the run

    def brings_others(base):
        """Whether a merge would bring along open PRs that --with does not name. Prints all that it would."""
        try:
            others = brought_along(cwd, pr, base)
        except (Fail, subprocess.TimeoutExpired) as e:
            what = f"could not check which other open PRs a merge would bring along ({e})"
            if into:
                raise Fail(f"{what}; not merged, run this again") from e
            warn(what)
            return False
        for o in others:
            print(f"a merge of this PR also lands {o['url']} ({o['title']})")
        unnamed = [o["number"] for o in others if not {str(o["number"]), o["url"]} & set(a.with_prs)]
        if unnamed:
            print(f"a go for this PR alone does not cover {', '.join(f'#{n}' for n in unnamed)}. If the user's go does, add "
                  f"{' '.join(f'--with {n}' for n in unnamed)} to the merge; else merge them first, or take their commits off this branch")
        return bool(unnamed)

    while True:
        try:
            pr = poll(cwd, a.pr)
            if (a.merge or a.merge_if_only) and not into:
                into = default_branch(cwd, pr)
        except _Gone:
            # The worktree was torn down under a running watch (another session, a second watch
            # that merged first). The PR is what is being watched, so carry on by its URL.
            if not pr.get("url"):
                raise
            warn(f"{cwd} was removed; watching {pr['url']} from {ctx.main_root}")
            cwd, a.pr = ctx.main_root, pr["url"]
            os.chdir(cwd)
            continue
        except (Fail, subprocess.TimeoutExpired) as e:
            consecutive_fails += 1
            warn(f"poll failed ({consecutive_fails} consecutive): {e}")
            if "no pull requests found" in str(e) and consecutive_fails >= 3:
                raise Fail(f"{ctx.branch} has no PR (gh found none in 3 polls); open one with `pr-flow open`")
            if consecutive_fails >= 10:
                raise Fail("gh failed 10 polls in a row; giving up")
            verdict = None
        else:
            consecutive_fails = 0
            owner, repo = pr_owner_repo(pr)
            queue_reruns(owner, repo)
            if a.pr:
                ctx.branch = pr.get("headRefName") or ctx.branch
            base = pr.get("baseRefName") or branch_base(ctx.main_root, ctx.branch)
            if into and base != into and pr.get("state") == "OPEN":
                verdict = "other-base"
                break
            if not required_read and pr.get("state") == "OPEN":
                required, required_read = required_checks(cwd, base, owner, repo), True
            if pr.get("headRefOid") != last_head:
                interval, last_head = a.interval, pr.get("headRefOid")
                no_checks_since = None
                grace_expired = False
                fail_since = None
                if into and pr.get("state") == "OPEN" and brings_others(base):
                    verdict = "brings-others"
                    break
            expected = pushed_head(cwd, ctx.branch) if pr.get("state") not in ("MERGED", "CLOSED") else None
            if a.head and pr.get("state") == "OPEN" and not any(agreed(sha, base) for sha in (expected, pr["headRefOid"]) if sha):
                raise Fail(f"{pr['url']} is at {pr['headRefOid'][:12]}, which is not just the approved {a.head} with {base} "
                           "brought in; not merged")
            stale = bool(expected) and pr.get("headRefOid") != expected
            if stale:
                # Same grace window as an empty rollup: a head that never catches up (a PR whose
                # head branch is not this one) must not stall for the whole timeout, but a verdict
                # on it is unverified, so --merge refuses below exactly as after an empty rollup.
                now = time.time()
                stale_since = stale_since or now
                if now - stale_since >= a.no_checks_grace:
                    warn(f"PR head {str(pr.get('headRefOid'))[:7]} still not the pushed {expected[:7]} after "
                         f"{now - stale_since:.0f}s; classifying it anyway (--merge will refuse)")
                    grace_expired = True
                    stale = False
                else:
                    warn(f"PR head {str(pr.get('headRefOid'))[:7]} is not the pushed {expected[:7]} yet; waiting for GitHub")
                    no_checks_since = None
            else:
                stale_since = None

            def unresolved():
                try:
                    threads["n"], threads["outdated"] = unresolved_threads(cwd, pr["number"], owner=owner, repo=repo)
                except (Fail, subprocess.TimeoutExpired) as e:
                    warn(f"could not check review threads: {e}")
                    raise _Retry from e
                return threads["n"]

            # A merge the user authorized covers leaving draft; without this the watch ends on "PR is
            # a draft" and needs a second round. Re-polled before classifying, as GitHub updates it.
            readied = bool(pr.get("isDraft") and pr.get("state") == "OPEN" and (a.merge or (
                a.merge_if_only and paths_outside(ctx, cwd, pr.get("headRefOid"), base, a.merge_if_only) == []
                and deploys_on_merge(cwd, base, pr.get("headRefOid")) is None)))
            if readied:
                gh("pr", "ready", pr.get("url") or str(pr["number"]), cwd=cwd)
                print(f"marked draft PR {pr.get('url', '')} ready for review: its merge is authorized", flush=True)
            def judge(checks_settled=False):
                nonlocal seen_runs
                seen_runs = []

                def runs():
                    nonlocal seen_runs, runs_read
                    try:
                        seen_runs, runs_read = newest_runs(cwd, pr.get("headRefOid") or "", owner=owner, repo=repo), pr.get("headRefOid")
                    except _Retry:
                        # Without a check in all the grace, and no word of a run either, the result is unverified as it is.
                        if not checks_settled or runs_read == pr.get("headRefOid"):
                            raise
                    return seen_runs
                try:
                    return classify(pr, unresolved, runs, required, a.draft, checks_settled)
                except _Retry:
                    return None

            verdict = None if stale or readied else judge()
            if verdict == "checks-failed":
                fail_since = fail_since or time.time()
                if hold_failure(base, owner, repo):
                    verdict = None
            elif not stale:
                fail_since = None

            unknown_polls = unknown_polls + 1 if verdict == "mergeable-unknown" else 0
            if unknown_polls >= MAX_UNKNOWN_POLLS:
                print(f"GitHub still reports this head's mergeability UNKNOWN after {unknown_polls} polls; "
                      "not calling it green")
                verdict = "timeout"
            elif unknown_polls:
                verdict = None

            if verdict == "green-no-checks":
                # Empty statusCheckRollup: could be a repo with no CI (or no workflow whose
                # paths filter matches this PR), or the gap between the push and GitHub Actions
                # registering its check runs. The two are told apart by asking GitHub for
                # workflow runs on this head: zero runs on a head GitHub already calls
                # mergeable, held for --no-runs-confirm, is a verified "no CI applies" green
                # that --merge may act on — but only when the base requires no check and no
                # workflow's triggers admit this head: otherwise zero runs only means GitHub has
                # not dispatched it yet (seen 10 min late, and a merge 36s after a push). Anything
                # less certain polls through the grace window (reset whenever the head moves) and
                # comes out unverified, which --merge refuses.
                now = time.time()
                if no_checks_since is None:
                    no_checks_since = now
                elapsed = now - no_checks_since
                runs = None
                merge_state = pr.get("mergeStateStatus")
                if (not grace_expired and elapsed >= a.no_runs_confirm
                        and merge_state in ("CLEAN", "BLOCKED") and required == set()
                        and workflow_on(pr.get("headRefOid") or "", base) is None):
                    runs = workflow_runs_for(cwd, pr.get("headRefOid") or "", owner=owner, repo=repo)
                if runs == 0 and elapsed >= a.no_runs_confirm:
                    state = "mergeable" if merge_state == "CLEAN" else "held only by branch protection"
                    if not awaiting:
                        print(f"no workflow run exists for this head after {elapsed:.0f}s and GitHub reports it "
                              f"{state}; no CI applies to this PR, treating as green")
                    verdict = judge(checks_settled=True)
                elif elapsed >= a.no_checks_grace:
                    verdict = judge(checks_settled=True)
                    if verdict and verdict != "checks-failed":
                        print(f"no checks reported for this head after {elapsed:.0f}s; treating as green")
                        grace_expired = True
                else:
                    verdict = None
            else:
                no_checks_since = None

            method = why_not = None
            if verdict in ("green", AWAITING):   # only a PR that is otherwise done needs these reads
                try:
                    method, why_not = method_for(cwd, pr, base)
                except (Fail, subprocess.TimeoutExpired) as e:
                    warn(f"{UNREAD}: {e}")
                    verdict = None
                else:
                    if not (method or why_not):
                        warn(f"{NOT_SAID}; waiting for that")
                        verdict = None
                    elif not method:
                        verdict = "conflict"

            # Last, so that no way to a green verdict goes around it.
            if a.await_approval and not grace_expired:
                try:
                    waits = verdict == AWAITING or (verdict == "green" and not approved_by_a_person(cwd, pr))
                except (Fail, subprocess.TimeoutExpired) as e:
                    warn(f"could not read the reviews: {e}")
                    waits = True
                if waits:
                    verdict = None
                    if not awaiting:
                        warn(f"CI is green; waiting for {', '.join(human_gated(pr)) or 'an approval of ' + str(pr.get('headRefOid'))[:7]}, then merging {pr.get('url')}")
                awaiting = waits

        if verdict:
            break
        if time.time() >= deadline:
            verdict = "checks-failed" if fail_since else AWAITING if awaiting else "timeout"
            break
        fresh = no_checks_since is not None and time.time() - no_checks_since < a.no_checks_grace
        if awaiting:
            interval = APPROVAL_POLL
        elif fresh or unknown_polls or (stale_since is not None and not grace_expired):
            # An empty rollup, UNKNOWN mergeability or lagging PR head resolves within seconds either way; backing off
            # toward --interval-max here is what turned a ready PR into a multi-minute wait. A head
            # still stale, or a run still waiting, past the grace window backs off again.
            interval = min(interval, a.no_checks_poll)
        wait = interval
        # Only the end of a running check run is sure to send an event: not a commit status, the CodeQL run of GitHub's
        # default setup, a required check that has not reported, or a hold on a failed or rerun check.
        running = split_checks(pr)[1]
        if (events.on and running and not (consecutive_fails or stale_since or fail_since)
                and all(c.get("__typename") == "CheckRun" and c.get("workflowName") != "CodeQL" and not c.get("held") for c in running)):
            wait = QUIET_POLL
        left = max(0.0, deadline - time.time())
        counted = consecutive_fails or unknown_polls   # their limits count reads, so an event may not shorten these waits
        waiting = silent_runs(live_checks(pr), lambda: seen_runs)[1]
        warn(f"next poll in {wait:.0f}s" + (", or when GitHub reports a change" if events.on and not counted else "")
             + (f"; not finished: {', '.join(waiting)}" if waiting else ""))
        if counted:
            time.sleep(min(wait, left) * SLEEP_SCALE)
        else:
            events.pause(min(wait, left) * SLEEP_SCALE, pr.get("url"), ctx.main_root, left)
        interval = a.interval if awaiting else min(wait * 1.5, a.interval_max)

    events.stop()   # before a merge, which its signal handlers could cut short
    if verdict == "green" and a.draft:
        verdict = AWAITING  # --draft watches CI only; it never reports a PR merge-ready
    st = load_state(ctx, ctx.branch, pr.get("number"))
    if verdict in FIX_CLASS:
        st["attempts"] += 1
        save_state(ctx, ctx.branch, st)
        if verdict == "checks-failed":
            print_failed_checks(pr, cwd, base, faults, silent_runs(live_checks(pr), lambda: seen_runs)[0])
        elif verdict == "review":
            blocked = pr.get("mergeStateStatus") == "BLOCKED"
            if threads["n"] > 0 or pr.get("reviewDecision") == "CHANGES_REQUESTED" or not blocked:
                print(f"{threads['n']} unresolved review thread(s) ({threads['outdated']} outdated, not counted); "
                      f"reviewDecision={pr.get('reviewDecision') or '-'}")
            if blocked:
                print("blocked by branch protection (approval or required check missing)")
        elif verdict == "conflict" and why_not == NO_METHOD:
            print(f"{NO_METHOD}. That is for the user to decide: report it and stop")
        elif verdict == "conflict" and why_not and not rebase_helps(cwd, pr, base):
            print("GitHub refuses to rebase this branch, and nothing was found here that a rebase by hand would mend. "
                  "Likely it has over 100 commits, or a rule of the base branch forbids a rebase. That is for the user "
                  "to decide: report it and stop")
        elif verdict == "conflict":
            why = ONLY_REBASE if known_methods(cwd, base, pr) == ["rebase"] else ""
            print(f"{why_not or 'conflicts with base'}; in the worktree: "
                  f"{sync_hint(ctx, cwd, base, why)}, watch again")
        if st["attempts"] > MAX_ATTEMPTS:
            print(f"{st['attempts'] - 1} fix rounds used on this PR and this {_ordinal(st['attempts'])} verdict is still {verdict}")
            verdict = "attempts-exhausted"
    elif verdict == "timeout" and (waiting := silent_runs(live_checks(pr), lambda: seen_runs)[1]):
        print(f"workflow run(s) not finished: {', '.join(waiting)}")
    elif verdict == AWAITING:
        waits = human_gated(pr) + ([f"the draft to be marked ready for review (`gh pr ready {pr.get('url', '')}`)"]
                                   if pr.get("isDraft") else [])
        nothing = "an approval" if a.await_approval else "nothing CI-side (--draft never reports merge-ready)"
        print(f"CI is green; waiting on {', '.join(waits) or nothing} — a person's step, not a fix: report it and stop"
              + ("; if the user already said to merge it, `pr-flow watch --merge --await-approval` waits for it"
                 if a.merge and not a.await_approval else ""))
    elif verdict == "other-base":
        print(f"not merged: this PR targets {base}, not {into}, so {into} would not get its change. If {base} is another PR's "
              f"branch, merge that PR first, then retarget this one: gh pr edit {pr.get('url')} --base {into}. If the user "
              f"means it to go into {base}: --into {base}")
    elif verdict in ("green", "merged"):
        st["attempts"] = 0
        save_state(ctx, ctx.branch, st)
        if verdict == "green" and pr.get("mergeStateStatus") == "BEHIND":
            print(f"head is behind origin/{base}; a repo that requires up-to-date branches will refuse the merge "
                  f"— in the worktree: {sync_hint(ctx, cwd, base)}, watch again")
        if verdict == "green" and why_not:
            print(f"{why_not}. So it lands as one squashed commit")
    if verdict == "green" and (a.merge or a.merge_if_only):
        if grace_expired:
            print("this head's checks are unverified (none reported, or the PR head lagged the push); "
                  "refusing --merge — once checks report on it, run pr-flow watch --merge again; if this "
                  "change has no CI at all, the merge is the user's to make by hand")
        else:
            allowed = ", ".join(a.merge_if_only or [])
            outside = paths_outside(ctx, cwd, pr.get("headRefOid"), base, a.merge_if_only) if a.merge_if_only else []
            if outside is None:
                print(f"could not list the files this PR changes; not merging under --merge-if-only {allowed}")
            elif outside:
                print(f"PR changes {len(outside)} path(s) outside {allowed} (e.g. {outside[0]}); "
                      "not merging — it needs the user's approval")
            elif a.merge_if_only and (deploys := deploys_on_merge(cwd, base, pr.get("headRefOid"))) is not None:
                print(f"this repo deploys on merge ({DEPLOY_MARKER}: {deploys}); a standing approval "
                      "(--merge-if-only) does not cover a deploy — not merging; it needs the user's explicit go "
                      "(then: pr-flow watch --merge)")
            elif brings_others(base):
                verdict = "brings-others"
            else:
                verdict = do_merge(cwd, pr, method, deadline)
    elif verdict == "green" and not grace_expired:
        print("merge-ready. On the user's go, merge with `pr-flow watch --merge`, not `gh pr merge`: "
              "it merges exactly this commit and tears the worktree down")
        brings_others(base)
    if verdict == "merged" and not into:
        print(f"merged into {base}")
    elif verdict == "merged":
        commit, there = landed(ctx.main_root, pr, into)   # another session may have removed the worktree by now
        if there:
            print(f"on {into} as {commit}")
        else:
            verdict = "not-landed"
            print(f"GitHub merged this PR into {base}, but "
                  + (f"did not say whether {into} has it" if there is None else
                     f"{into} does not have the commit it became ({commit[:12]})") + "; keeping the worktree"
                  + (" — run this again" if there is None or base == into else
                     f". A PR merges only once: merge {base}, or take its commits to a new branch and PR. If {base} was "
                     f"squash-merged since, look on {into} for the change first: it is there under another commit"))
    if verdict == "merged" and (not ctx.is_main or worktree_for_branch(ctx.main_root, ctx.branch)):
        # Ruling 1: a PR merged by someone else may not yet be an ancestor of the base in
        # this worktree — teardown failing here must never turn a merged verdict into exit 2.
        os.chdir(ctx.main_root)  # never end as a process whose cwd was just removed
        wt = worktree_for_branch(ctx.main_root, ctx.branch)
        if not tip_in_pr_head(ctx.main_root, ctx.branch, pr):
            warn(f"{ctx.branch} has local commits the merged PR does not hold; keeping the worktree — "
                 "move them to a new branch with `pr-flow start`, then `pr-flow teardown`")
        elif wt is not None and a.caller_cwd and a.caller_cwd.is_relative_to(wt.resolve()):
            # Removing it would leave the caller's shell in a deleted directory, so its next command
            # fails with a getcwd error that reads like a failed merge.
            warn(f"merged, but the worktree is still here because your shell is inside it ({wt}). "
                 f"Finish with: {teardown_command(ctx, ctx.branch)}")
        else:
            try:
                teardown(ctx, ctx.branch, already_merged=True)
            except Fail as e:
                warn(f"teardown after merge failed: {e}")
    code = done("watch", verdict, pr.get("url", ""))
    if verdict in ("merged", "not-landed", "closed"):
        sys.stdout.flush()   # a signal ends the clean-up on the spot, and what was printed must be out by then
        events.give_back(pr.get("url"), ctx.main_root)
    return code


def _body_line(label):
    """A `<label>:` line with content on it or on the lines right after it, or a `## <label>`
    heading with content under it before the next heading."""
    return re.compile(rf"^(?:[ \t>*_-]*{label}:[*_]*[ \t]*(?:[\w`./]|(?=\n\s*\S))"
                      rf"|#+[ \t]+{label}:?[ \t]*(?=\n\s*[^\s#]))", re.M)


# A PR states how it was checked, so a reviewer can rerun it and a missing check is visible —
# and, apart from that, whether the real entry point was exercised, so a unit test or a
# synthetic input cannot pass for a live run.
VERIFIED_BY = _body_line("Verified by")
LIVE = _body_line("Live")
BODY_TEMPLATE = """<what changes for whom, and why>

Verified by: <each command you ran> (<what it returned>)
Live: <entry point and scenario on the real path> -> <what you saw>"""
# A non-test diff over SIMPLIFY_LINES needs a /simplify pass first, marked by a `Simplified:` trailer.
SIMPLIFY_LINES = 50
# What /simplify does not review: tests and stories, prose (Markdown, a repo's .wiki/) and lockfiles.
NOT_SIMPLIFIED = re.compile(
    r"(^|/)(tests?|__tests__)/|(^|/)test_[^/]*$|_test\.[^/]*$|\.(spec|test|stories)\.[^/]*$"
    r"|(^|/)\.wiki/|\.md$"
    r"|\.lock$|(^|/)(package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|bun\.lockb|go\.sum)$")


def strict_open(cwd):
    """Whether `open` asks for the evidence lines and the /simplify trailer: `git config pr-flow.strictOpen true`,
    with --global for every repo."""
    return git("config", "--type=bool", "--default=false", "pr-flow.strictOpen", cwd=cwd) == "true"


def unsimplified_lines(base, cwd):
    """Added + deleted lines /simplify has not seen: those of the commits after the newest one with a `Simplified:`
    trailer, else of the whole branch. Lines that only moved, and NOT_SIMPLIFIED files, do not count."""
    commits = git("log", "--format=%H %(trailers:key=Simplified,valueonly,separator=%x20)", f"origin/{base}..HEAD",
                  cwd=cwd).splitlines()
    seen = next((sha for sha, _, trailer in (c.partition(" ") for c in commits) if trailer.strip()), None)
    what = ["log", "-p", "--no-merges", "--format=", f"{seen}..HEAD", f"^origin/{base}"] if seen else ["diff", f"origin/{base}...HEAD"]
    added, deleted, header, counts = Counter(), Counter(), False, False
    for line in git("-c", "core.quotePath=false", *what[:1], "-U0", "--no-color", "--no-ext-diff", "--no-textconv",
                    "--no-renames", "--no-prefix", *what[1:], cwd=cwd, errors="replace").split("\n"):
        if line.startswith("diff --git "):
            header, counts = True, False
        elif line.startswith("@@"):
            header = False
        elif header and line.startswith(("--- ", "+++ ")):
            path = line[4:].rstrip("\t")
            counts = counts or (path != "/dev/null" and not NOT_SIMPLIFIED.search(path))
        elif counts and not header and line[:1] in ("+", "-"):
            (added if line[0] == "+" else deleted)[line[1:].strip()] += 1
    return sum(((added - deleted) + (deleted - added)).values())


# This machine's list of names that must not reach a public repo: one per line, `#` starts a comment.
PRIVATE_WORDS = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "pr-flow" / "private-words"


def private_name_hits(base, branch, text, cwd, tip="HEAD"):
    """`<place>: line <n>` for each PRIVATE_WORDS entry in what `open` would publish. It gives the list's line
    number, not the name, so the refusal is safe to paste. Every commit is read, since a push publishes them all."""
    try:
        listed = PRIVATE_WORDS.read_text().splitlines()
    except FileNotFoundError:
        return []
    names = [(n, re.compile(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", re.I))
             for n, entry in enumerate(listed, 1) if (name := entry.split("#")[0].strip())]
    if not names:
        return []
    commits = f"origin/{base}..{tip}"
    lines = [("the branch name", branch), ("the PR title or body", text),
             ("a commit message", git("log", "--format=%B", commits, cwd=cwd, errors="replace"))]
    path = ""
    for line in git("-c", "core.quotePath=false", "log", "-p", "-U0", "--format=", "--no-color", "--no-textconv",
                    "--no-renames", "--no-prefix", commits, cwd=cwd, errors="replace").split("\n"):
        if line.startswith("+++ "):
            path = line[4:]
        if line.startswith("+"):
            lines.append((path, line))
    return sorted({f"{place}: line {n}" for place, content in lines for n, name in names if name.search(content)})


def is_public(cwd):
    try:
        return gh("repo", "view", "--json", "visibility", "--jq", ".visibility", cwd=cwd) == "PUBLIC"
    except Fail as e:
        warn(f"could not read the repo's visibility ({e}); treating it as public")
        return True


GITHUB_5XX = re.compile(r"HTTP 5\d\d|50[0234] (?:Bad Gateway|Service|Gateway|Internal)|Something went wrong")


def create_pr(args, cwd, head):
    """The URL `gh pr create` prints. A GitHub error is retried, after a look for a PR it made all the same."""
    for wait in (5, 15, 45, None):
        try:
            return gh(*args, cwd=cwd).splitlines()[-1]
        except Fail as e:
            said = str(e).rpartition("failed (rc ")[2]   # what gh said, without the body it was given
            if not GITHUB_5XX.search(said):
                raise
            if wait is None:
                raise Fail(f"GitHub failed 4 times to create the PR ({said}). The branch is pushed; run the same open again later")
            warn(f"GitHub failed to create the PR ({said}); trying again in {wait}s")
            time.sleep(wait * SLEEP_SCALE)
            if (made := pr_for_head(cwd, head)).get("state") == "OPEN":
                return made["url"]


def read_body(path):
    try:
        return sys.stdin.read() if path == "-" else Path(path).read_text()
    except OSError as e:
        raise Fail(f"--body-file {path}: {e.strerror}")


def live_body(cwd, url):
    return json.loads(gh("pr", "view", url, "--json", "body", cwd=cwd))["body"]


def body_mark(body):
    """What tells one PR body from another; GitHub may change its line ends."""
    return hashlib.sha256(body.replace("\r\n", "\n").strip().encode()).hexdigest()


def body_changed_on_github(ctx, cwd, url, body):
    """The gap to name when the open PR's body is not the one pr-flow wrote last: a person's edit or an attached
    video would be lost. Naming it once is enough, so the live body is saved and counts as seen from then on."""
    live = live_body(cwd, url)
    st = load_state(ctx, ctx.branch, int(url.rsplit("/", 1)[1]))
    if not live.strip() or body_mark(live) in (st.get("body"), body_mark(body)):
        return None
    saved = state_path(ctx, ctx.branch).with_suffix(".body.md")
    saved.write_text(live)
    save_state(ctx, ctx.branch, {**st, "body": body_mark(live)})
    return (f"the PR's body on GitHub is not the one pr-flow wrote, so somebody edited it. It is saved in {saved}: put what "
            "yours must keep into your file, then run this again to replace it")


def cmd_open(a):
    cwd = Path.cwd()
    ctx = repo_ctx(cwd)
    if ctx.branch == "HEAD":
        raise Fail("HEAD is detached; switch to a branch or run `pr-flow start <slug>` first")
    if protected(ctx.main_root, ctx.branch):
        raise Fail(f"refusing to open a PR from protected branch {ctx.branch}; open a worktree's:\n"
                   + worktree_commands(ctx.main_root, "open --body-file <path>"))
    base = live_base(ctx.main_root, ctx.branch)
    if git("rev-list", "--count", f"origin/{base}..HEAD", cwd=cwd) == "0":
        raise Fail(f"{ctx.branch} has no commits ahead of origin/{base}; did the commit fail "
                   "(e.g. a pre-commit hook)? Commit, then open again")
    gaps, strict = [], strict_open(cwd)
    if strict and not a.simplify_skipped and (lines := unsimplified_lines(base, cwd)) > SIMPLIFY_LINES:
        gaps.append(f"{lines} lines of code (> {SIMPLIFY_LINES}) have had no /simplify pass, so no commit after them has "
                    "a `Simplified:` trailer: run /simplify, apply what it finds, then commit with "
                    "`git commit --trailer 'Simplified: <what it cut>'` (or `git commit --amend --no-edit "
                    "--trailer ...`), or pass --simplify-skipped \"<reason>\"")
    changed = git("-c", "core.quotePath=false", "diff", "--name-only", f"origin/{base}...HEAD", cwd=cwd).splitlines()
    wiki = [p for p in changed if p.startswith(".wiki/")]
    if wiki and len(wiki) < len(changed):
        warn(f"this PR changes {len(wiki)} .wiki/ file(s) beside other work; a wiki capture belongs in its own PR "
             "(pr-flow start <slug>, then watch --merge-if-only .wiki/) so it does not wait on this one's review")
    try:
        fork_owner = gh("repo", "view", "--json", "isFork,owner", "--jq", 'if .isFork then .owner.login else "" end', cwd=cwd)
    except Fail as e:
        warn(f"could not tell whether origin is a fork ({e}); assuming not")
        fork_owner = ""
    # gh matches a branch selector against the PR head label, which a fork's PR spells owner:branch.
    head = f"{fork_owner}:{ctx.branch}" if fork_owner else ctx.branch
    pr = pr_for_head(cwd, head)
    if pr.get("state") == "MERGED":
        if tip_in_pr_head(ctx.main_root, ctx.branch, pr):
            raise Fail(f"PR for {ctx.branch} is already merged; run `pr-flow start` for new work")
        pr = {}  # an earlier PR that used this branch name; this work gets its own
    url = pr.get("url")
    new = not url or pr.get("state") == "CLOSED"
    body = read_body(a.body_file) if a.body_file else ""
    if new or a.body_file:
        unstated = len(gaps)
        if strict and not VERIFIED_BY.search(body):
            gaps.append("the PR body needs a `Verified by:` line naming the command(s) you ran and what they returned "
                        "(e.g. `Verified by: pytest -q (84 passed)`)")
        if strict and not LIVE.search(body):
            gaps.append("the PR body needs a `Live:` line naming the entry point and scenario you exercised on the real "
                        "path (e.g. `Live: curl /v1/chat with a 72k prompt -> coherent reply`), or saying why not: "
                        "`Live: NOT run — <why>`, or `Live: n/a — <why>` for a change with no runtime path (docs, wiki); "
                        "a unit test or synthetic input is `Verified by:`, not `Live:`")
        if len(gaps) > unstated and not body.strip():
            gaps.append(f"so write the body to a file and pass --body-file <path> (or - for stdin):\n{BODY_TEMPLATE}")
        if a.simplify_skipped:
            body = f"{body.rstrip()}\n\nSimplify skipped: {a.simplify_skipped}\n".lstrip()
    if not new and a.body_file and not body.strip():
        gaps.append(f"--body-file {a.body_file} is empty; leave it out to keep the PR's text")
    if not new and a.body_file and not gaps and (gap := body_changed_on_github(ctx, cwd, url, body)):
        gaps.append(gap)
    if a.simplify_skipped:
        print(f"simplify skipped: {a.simplify_skipped}")
    hits = private_name_hits(base, ctx.branch, f"{a.title or ''}\n{body}", cwd)
    if hits and is_public(cwd):
        gaps.append(f"this repo is public and the PR would publish names listed in {PRIVATE_WORDS}:\n  "
                    + "\n  ".join(hits) + "\n  reword them; a name in an earlier commit needs that commit rewritten")
    if gaps:
        raise Fail(f"{'not opened' if new else 'PR not updated'}, nothing pushed. Fix all of this, then run it again:\n- " + "\n- ".join(gaps))
    git("push", "-q", "-u", "origin", ctx.branch, cwd=cwd)
    edits = [*(["--title", a.title] if a.title else []), *(["--body", body] if body else [])]
    if new:
        args = ["pr", "create", "--head", head, "--base", base]
        args += edits
        if not (a.title and body):
            args.append("--fill")
        if a.draft:
            args.append("--draft")
        url = create_pr(args, cwd, head)
        with contextlib.suppress(Fail, subprocess.TimeoutExpired):   # the PR is open, whatever this read does
            body = body or live_body(cwd, url)   # what --fill took from the commits
    elif edits:
        gh("pr", "edit", url, *edits, cwd=cwd)
        print(f"updated the PR's {' and '.join(e[2:] for e in edits[::2])}")
    if body:
        save_state(ctx, ctx.branch, {**load_state(ctx, ctx.branch, int(url.rsplit("/", 1)[1])), "body": body_mark(body)})
    print(url)
    return done("open", "ok", url)


def what_blocks(cwd, pr, required):
    """Everything between an open PR and its merge, not only the first thing as `watch` reports it."""
    owner, repo = pr_owner_repo(pr)
    named = lambda cs: ", ".join(str(check_name(c)) for c in cs[:6]) + (", ..." if len(cs) > 6 else "")
    out = ["still a draft"] if pr.get("isDraft") else []
    failed, running = split_checks(pr)
    checks = live_checks(pr)
    runs = lambda: newest_runs(cwd, pr.get("headRefOid") or "", owner, repo)
    try:
        replaced, (silent, unfinished) = replaced_checks(failed, runs), silent_runs(checks, runs)
    except _Retry:
        replaced, silent, unfinished = [], [], []
        out.append("workflow runs could not be read")
    if failed := [c for c in failed if c not in replaced]:
        out.append(f"{len(failed)} check(s) failed: {named(failed)}")
    if running := running + replaced:
        out.append(f"{len(running)} check(s) running: {named(running)}")
    if silent:
        out.append(f"workflow run(s) ended without passing: {', '.join(silent)}")
    if unfinished:
        out.append(f"workflow run(s) not finished: {', '.join(unfinished)}")
    if missing := sorted((required or set()) - {check_name(c) for c in checks}):
        out.append(f"required check(s) not reported yet: {', '.join(missing)}")
    elif not checks:
        out.append("no checks reported (CI has not started, or none runs for this change)")
    if pr.get("mergeable") == "CONFLICTING" or pr.get("mergeStateStatus") == "DIRTY":
        out.append(f"conflicts with {pr.get('baseRefName')}")
    elif pr.get("mergeStateStatus") == "BEHIND":   # GitHub says so only where the base takes no PR that is behind it
        out.append(f"behind {pr.get('baseRefName')}, which takes only up-to-date branches")
    elif "UNKNOWN" in (pr.get("mergeable"), pr.get("mergeStateStatus")):
        out.append("GitHub is still working out whether it can merge; ask again")
    if pr.get("mergeable") == "MERGEABLE":   # one with a conflict cannot be rebased either
        try:
            method, why_not = method_for(cwd, pr, pr["baseRefName"])
            if not method:
                out.append(why_not or NOT_SAID)
        except (Fail, subprocess.TimeoutExpired) as e:
            out.append(f"{UNREAD} ({e})")
    try:
        if n := unresolved_threads(cwd, pr["number"], owner, repo)[0]:
            out.append(f"{n} unresolved review thread(s): pr-flow threads {pr['url']}")
    except (Fail, subprocess.TimeoutExpired) as e:
        out.append(f"review threads could not be read ({e})")
    if pr.get("reviewDecision") == "CHANGES_REQUESTED":
        out.append("a reviewer asked for changes")
    out += [f"waits on a person: {gate}" for gate in human_gated(pr)]
    if not out and pr.get("mergeStateStatus") == "BLOCKED":
        out.append("blocked by a branch-protection rule")
    return out


def carries_a_stack(cwd, pr):
    """Whether a PR into this one's head branch is stacked on it: not on a fork's branch, which may carry the name of one
    here, nor on a long-lived branch, which has a release PR open while work goes into it."""
    return not pr["isCrossRepository"] and not protected(cwd, pr["headRefName"])


def stack_urls(cwd, prs):
    """URLs of the open PRs below or above one of `prs` in a stack, without `prs` themselves."""
    known = {pr["url"] for pr in prs}
    out = []
    for owner, repo in {pr_owner_repo(pr) for pr in prs}:
        rows = json.loads(gh("pr", "list", "-R", f"{owner}/{repo}", "--state", "open", "--limit", "1000", "--json",
                             "url,headRefName,baseRefName,isCrossRepository", cwd=cwd))
        heads = {r["headRefName"]: r for r in rows if carries_a_stack(cwd, r)}
        todo = [r for r in rows if r["url"] in known]
        while todo:
            r = todo.pop()
            near = [heads[r["baseRefName"]]] if r["baseRefName"] in heads else []
            if heads.get(r["headRefName"]) is r:
                near += [above for above in rows if above["baseRefName"] == r["headRefName"]]
            new = [n for n in near if n["url"] not in known]
            known |= {n["url"] for n in new}
            out += [n["url"] for n in new]
            todo += new
    return out


def cmd_status(a):
    cwd = Path.cwd()
    ctx = repo_ctx(cwd)
    refs = a.prs
    if not refs and (protected(ctx.main_root, ctx.branch) or ctx.branch == "HEAD"):
        refs = gh("pr", "list", "--author", "@me", "--state", "open", "--limit", "100", "--json", "url", "--jq", ".[].url",
                  cwd=cwd).split()
        if not refs:
            return done("status", "ok", "you have no open PR in this repo")
    with ThreadPoolExecutor(6) as pool:
        prs = list(pool.map(lambda ref: poll(cwd, ref), refs or [None]))
        prs += pool.map(lambda url: poll(cwd, url), stack_urls(cwd, [pr for pr in prs if pr["state"] == "OPEN"]))
        prs = list({pr["url"]: pr for pr in prs}.values())
        by_head = {(pr_owner_repo(pr), pr["headRefName"]): pr for pr in prs
                   if pr["state"] == "OPEN" and carries_a_stack(cwd, pr)}

        def below(pr):
            """The PRs `pr` is stacked on, the lowest first."""
            chain = []
            while (pr := by_head.get((pr_owner_repo(pr), pr["baseRefName"]))) and pr not in chain:
                chain.insert(0, pr)
            return chain

        prs.sort(key=lambda pr: (pr_owner_repo(pr), [p["number"] for p in [*below(pr), pr]]))
        required = functools.cache(lambda base, owner, repo: required_checks(cwd, base, owner, repo))
        blocks = list(pool.map(lambda pr: what_blocks(cwd, pr, required(pr["baseRefName"], *pr_owner_repo(pr)))
                               if pr["state"] == "OPEN" else [], prs))
    ready = 0
    for pr, why in zip(prs, blocks):
        under = below(pr)
        why += [f"merge {under[-1]['url']} first: it is stacked on that"] if under else []
        print(f"{pr['url']}  {pr.get('title', '')}")
        if pr["state"] != "OPEN":
            print(f"  {pr['state'].lower()}")
            continue
        ready += not why
        print("".join(f"  - {w}\n" for w in why) or "  ready to merge\n", end="")
    return done("status", "ok", f"{ready} of {len(prs)} ready to merge; listed in merge order")


REPLY_M = ("mutation($t:ID!,$b:String!){addPullRequestReviewThreadReply(input:{pullRequestReviewThreadId:$t,body:$b})"
           "{comment{url}}}")
RESOLVE_M = "mutation($t:ID!){resolveReviewThread(input:{threadId:$t}){thread{isResolved}}}"
COMMENT_CHARS = 2000


def cmd_threads(a):
    cwd = Path.cwd()
    pr = poll(cwd, a.pr)
    threads = {t["id"]: t for t in review_threads(cwd, pr["number"], *pr_owner_repo(pr)) if not t.get("isResolved")}
    if bool(a.reply) != bool(a.body_file):
        raise Fail("--reply <thread id> and --body-file <path> go together")
    # GitHub takes any thread's id, so a wrong one would answer or close a thread on another PR.
    if unknown := [t for t in [*([a.reply] if a.reply else []), *a.resolve] if t not in threads]:
        raise Fail(f"not an unresolved review thread of {pr['url']}: {', '.join(unknown)}; nothing was sent")
    if a.reply:
        body = read_body(a.body_file)
        if not body.strip():
            raise Fail(f"--body-file {a.body_file} is empty; nothing was sent")
        sent = graphql(cwd, REPLY_M, "-f", f"t={a.reply}", "-f", f"b={body}")
        print(f"replied: {sent['addPullRequestReviewThreadReply']['comment']['url']}")
    for t in dict.fromkeys(a.resolve):
        graphql(cwd, RESOLVE_M, "-f", f"t={t}")
        print(f"resolved: {t}")
        del threads[t]
    if not (a.reply or a.resolve):
        for t in threads.values():
            print(f"--- {t['id']}  {t['path']}:{t.get('line') or t.get('originalLine') or '-'}"
                  + ("  (outdated)" if t.get("isOutdated") else ""))
            comments = t["comments"]["nodes"]
            for c in comments:
                body = c["body"].strip()
                cut = f"\n... {len(body) - COMMENT_CHARS} more characters" if len(body) > COMMENT_CHARS else ""
                print(f"{(c.get('author') or {}).get('login', 'ghost')} {c['url']}\n{body[:COMMENT_CHARS]}{cut}\n")
            if (more := t["comments"]["totalCount"] - len(comments)) > 0:
                print(f"... {more} more replies")
    return done("threads", "ok", f"{len(threads)} unresolved on {pr['url']}")


def named_branch(ctx, name):
    """The branch a command is given, or the checked-out one. The slug given to `start` names it the same way here."""
    branch = name or ctx.branch
    if "/" not in branch and not has_branch(ctx.main_root, branch):
        branch = next((b for b in (branch_name(branch), f"feat/{branch}") if has_branch(ctx.main_root, b)), branch)
    return branch


def cmd_teardown(a):
    cwd = Path.cwd()
    ctx = repo_ctx(cwd)
    if a.discard and not a.branch:
        raise Fail("--discard throws work away, so name the branch: pr-flow teardown <branch> --discard")
    branch = named_branch(ctx, a.branch)
    if branch == "HEAD":
        raise Fail("HEAD is detached; name the branch: pr-flow teardown <branch>")
    wt = worktree_for_branch(ctx.main_root, branch)
    if wt is not None and a.caller_cwd and a.caller_cwd.is_relative_to(wt.resolve()):
        raise Fail(f"your shell is inside the worktree this would remove ({wt}), which would leave it in a "
                   f"deleted directory. Run: {teardown_command(ctx, branch)}")
    if not ctx.is_main:
        os.chdir(ctx.main_root)  # never end as a process whose cwd was just removed
    teardown(ctx, branch, discard=a.discard)
    return done("teardown", "ok", branch)


def cmd_gc(a):
    cwd = Path.cwd()
    ctx = repo_ctx(cwd)
    root = ctx.main_root
    os.chdir(root)
    swept, kept = [], []
    for path, branch in worktrees(root):
        if path.resolve() == root.resolve() or not branch:
            continue
        if a.caller_cwd and a.caller_cwd.is_relative_to(path.resolve()):
            # As in watch: removing it would leave the caller's shell in a deleted directory.
            warn(f"kept {branch}: your shell is inside its worktree ({path}). If it is merged, finish "
                 f"with: {teardown_command(ctx, branch)}")
            kept.append(branch)
        elif pr_merged_on_github(root, branch):
            try:
                teardown(ctx, branch, dry_run=a.dry_run, already_merged=True)
                swept.append(branch)
            except Fail as e:
                warn(str(e))
                kept.append(branch)
        else:
            kept.append(branch)
    if a.dry_run:
        print("would sweep: " + (", ".join(swept) or "-"))
        print("kept:  " + (", ".join(kept) or "-"))
        return done("gc", "dry-run", f"{len(swept)} would-sweep")
    print("swept: " + (", ".join(swept) or "-"))
    print("kept:  " + (", ".join(kept) or "-"))
    return done("gc", "ok", f"{len(swept)} swept")


def main(argv=None):
    p = argparse.ArgumentParser(prog="pr-flow", description=__doc__.splitlines()[0])
    # Like `git -C`: lets an agent run a bare `pr-flow -C <worktree> watch` instead of
    # `cd <worktree> && pr-flow watch`, which a permission allow rule for pr-flow never matches.
    p.add_argument("-C", dest="chdir", metavar="PATH", help="run as if started in PATH (e.g. the worktree)")
    sub = p.add_subparsers(dest="verb", required=True)
    s = sub.add_parser("start", help="create branch + worktree off the base branch")
    s.add_argument("slug", nargs="?")
    s.add_argument("--base")
    s.add_argument("--pr", metavar="N", help="adopt open PR N's branch (number or URL): the worktree starts at its "
                                            "head and open/watch reuse the PR")
    s.add_argument("--carry", nargs="*", default=None,
                    help="move uncommitted main-checkout changes into the worktree: bare for "
                         "all of them, or one or more paths for specific ones")
    s.add_argument("--leave-dirty", action="store_true",
                    help="start even though the main checkout has uncommitted changes, leaving them "
                         "on main untouched (e.g. another session's work)")
    s.set_defaults(fn=cmd_start)
    o = sub.add_parser("open", help="push the branch and open its PR, or update the one it has")
    o.add_argument("--title")
    o.add_argument("--body-file", metavar="PATH",
                   help="the PR body, or - for stdin; replaces the body of a PR that is open already; with git config pr-flow.strictOpen a new PR's needs a `Verified by: <command> (<result>)` line and a "
                        "`Live: <what you exercised on the real path>` line (or `Live: NOT run — <why>`, `Live: n/a — <why>`)")
    o.add_argument("--draft", action="store_true")
    o.add_argument("--simplify-skipped", metavar="REASON",
                   help=f"with git config pr-flow.strictOpen, open with over {SIMPLIFY_LINES} lines of code that no commit's `Simplified:` trailer covers; "
                        "the reason goes into a new PR's body")
    o.set_defaults(fn=cmd_open)
    w = sub.add_parser("watch", help="wait for the PR's terminal verdict")
    w.add_argument("pr", nargs="?", help="PR number or URL (default: the checked-out branch's PR)")
    m = w.add_mutually_exclusive_group()
    m.add_argument("--merge", action="store_true", help="merge when green, by a method the repo allows (merge commit, else rebase, "
                        "else squash); only when the user said so")
    m.add_argument("--merge-if-only", metavar="PREFIX", action="append",
                   help="merge when green only if every changed path is PREFIX or under it (e.g. .wiki/); "
                        "repeat for several; for a class of PR the user standing-approved")
    m.add_argument("--draft", action="store_true",
                   help="watch a draft PR's CI; reports ci-green-awaiting-review, never green, so it never merges")
    w.add_argument("--head", metavar="SHA", help="with --merge: merge only this commit, the one that was reviewed or approved; "
                                                 "it still counts when only the base came in since, by a merge or a rebase, and "
                                                 "any other push ends the watch unmerged")
    w.add_argument("--into", metavar="BRANCH", help="with --merge: the branch the PR may merge into (default: the repo's default "
                                                    "branch); a PR that targets another one ends the watch unmerged")
    w.add_argument("--with", dest="with_prs", metavar="PR", nargs="+", action="extend", default=[],
                   help="with --merge: other open PRs (numbers or URLs) that this merge may bring along, because the branch holds "
                        "their commits. One that is not named ends the watch unmerged")
    w.add_argument("--await-approval", action="store_true",
                   help="with --merge: once CI is green, wait for a person's approval and then merge, even in a repo that "
                        "does not require one")
    w.add_argument("--timeout", type=float, help="seconds before giving up (default: 3600, with --await-approval 86400)")
    w.add_argument("--interval", type=float, default=15)
    w.add_argument("--interval-max", type=float, default=60)
    w.add_argument("--no-checks-grace", type=float, default=300,
                    help="seconds to keep polling an empty statusCheckRollup before treating it as green")
    w.add_argument("--no-runs-confirm", type=float, default=20,
                    help="seconds an empty rollup must show zero Actions runs for the head (and a CLEAN merge "
                         "state) before it counts as a verified no-CI green")
    w.add_argument("--no-checks-poll", type=float, default=15,
                    help="poll interval cap while the rollup is empty (no backoff toward --interval-max)")
    w.set_defaults(fn=cmd_watch)
    y = sub.add_parser("sync", help="bring a branch up to date with its base, and every PR of yours stacked on it")
    y.add_argument("branch", nargs="?", help="default: the checked-out branch")
    y.add_argument("--rebase", action="store_true",
                   help="allow rewriting pushed commits: rebase and force-push (with a lease, old commits kept as a backup); "
                        "only when the user said so")
    y.set_defaults(fn=cmd_sync)
    st = sub.add_parser("status", help="everything that still blocks each PR, with its stack, in merge order")
    st.add_argument("prs", nargs="*", metavar="PR", help="PR numbers or URLs (default: the checked-out branch's PR; on the "
                                                         "main branch, your open PRs in this repo)")
    st.set_defaults(fn=cmd_status)
    th = sub.add_parser("threads", help="list a PR's unresolved review threads, or reply to or resolve one")
    th.add_argument("pr", nargs="?", help="PR number or URL (default: the checked-out branch's PR)")
    th.add_argument("--reply", metavar="ID", help="reply to this thread with --body-file")
    th.add_argument("--body-file", metavar="PATH", help="the reply, or - for stdin")
    th.add_argument("--resolve", metavar="ID", action="append", default=[], help="resolve this thread; repeat for several")
    th.set_defaults(fn=cmd_threads)
    t = sub.add_parser("teardown", help="remove the worktree and delete the merged branch")
    t.add_argument("branch", nargs="?")
    t.add_argument("--discard", action="store_true",
                   help="throw away unmerged and uncommitted work, only when the user said so: kept as a backup for 30 days; "
                        "deletes origin's branch, which closes its PR, only when the PR is yours")
    t.set_defaults(fn=cmd_teardown)
    g = sub.add_parser("gc", help="tear down every worktree whose PR is merged")
    g.add_argument("--dry-run", action="store_true")
    g.set_defaults(fn=cmd_gc)
    a = p.parse_args(argv)
    try:
        # The calling shell's cwd, before -C: watch must not remove a worktree the shell sits in.
        a.caller_cwd = Path.cwd().resolve()
    except OSError:
        a.caller_cwd = None
    try:
        if a.chdir:
            try:
                os.chdir(a.chdir)
            except OSError as e:
                gone = Path(os.path.abspath(a.chdir))
                if (a.fn is not cmd_teardown or gone.parent.parts[-2:] != (".claude", "worktrees")
                        or os.path.exists(gone) or not os.access(gone.parents[2], os.X_OK)):
                    raise Fail(f"-C {a.chdir}: {e.strerror}")
                # `watch --merge` removed it already: finish from the main checkout, if a branch is left.
                os.chdir(gone.parents[2])
                left = git("for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines()
                a.branch = a.branch or next((b for b in left if b.replace("/", "-") == gone.name), None)
                if not a.branch:
                    warn(f"{gone} and its branch are already gone")
                    return done("teardown", "ok", gone)
        global RUN_IN
        RUN_IN = Path.cwd()
        return a.fn(a)
    except Fail as e:
        warn(str(e))
        return 2
    except _Gone as e:
        warn(f"{e} was removed while pr-flow ran in it; run it again from the main checkout")
        return 2


if __name__ == "__main__":
    sys.exit(main())
