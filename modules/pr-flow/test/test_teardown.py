import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from pr_flow_testlib import from_the_other_side, gh_calls, git, run
from test_sync import flaky_git
from test_watch import pr, check, last


def merged_branch(repo, name="w"):
    """Start, commit, push, merge into origin/main the way GitHub would (merge commit on origin)."""
    root, origin = repo
    assert run("start", name, cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / f"feat-{name}"
    (wt / f"{name}.txt").write_text("x\n")
    git("add", f"{name}.txt", cwd=wt)
    git("commit", "-q", "-m", name, cwd=wt)
    git("push", "-q", "-u", "origin", f"feat/{name}", cwd=wt)
    git("fetch", "-q", "origin", cwd=root)
    git("merge", "-q", "--no-ff", "-m", "merge", f"origin/feat/{name}", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    return root, wt


def test_teardown_removes_worktree_branch_and_state(repo):
    root, wt = merged_branch(repo)
    (root / ".git" / "pr-flow").mkdir(exist_ok=True)
    (root / ".git" / "pr-flow" / "feat%2Fw.json").write_text("{}")
    r = run("teardown", "feat/w", cwd=root)
    assert r.returncode == 0, r.stderr
    assert not wt.exists()
    assert "feat/w" not in git("branch", "--list", cwd=root)
    assert not (root / ".git" / "pr-flow" / "feat%2Fw.json").exists()
    assert last(r) == "pr-flow: teardown ok feat/w"


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def cut_loose(name, **env):
    """A `sleep` called `name` whose parent has ended, started with these variables."""
    spawn = 'exec -a "$1" sleep 300 >/dev/null 2>&1 & echo $!'
    clean = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "PI_SESSION_ID", "DSH_SESSION_ID")}
    return int(subprocess.run(["bash", "-c", spawn, "_", name], capture_output=True, text=True, check=True,
                              env={**clean, **env}).stdout)


def test_teardown_stops_detached_processes_running_from_the_worktree(repo):
    root, wt = merged_branch(repo)
    detached = cut_loose(f"{wt}/.direnv/bin/inv", CLAUDECODE="1")
    editor = cut_loose(f"/usr/share/code/code {wt}", CLAUDECODE="1")
    by_hand = cut_loose(f"{wt}/serve")
    owned = subprocess.Popen(["bash", "-c", 'exec -a "$1" sleep 300', "_", f"{wt}/.direnv/bin/inv"])
    try:
        r = run("teardown", "feat/w", cwd=root)
        assert r.returncode == 0, r.stderr
        assert not alive(detached)
        assert f"stopping {detached}" in r.stderr
        assert owned.poll() is None and alive(editor)
        if Path("/proc/self/environ").exists():   # only Linux shows who started it
            assert alive(by_hand)
    finally:
        for pid in (detached, editor, by_hand, owned.pid):
            try:
                os.kill(pid, 9)
            except ProcessLookupError:
                pass
        owned.wait()


def test_teardown_spares_the_child_of_a_program_that_only_names_systemd(repo):
    root, wt = merged_branch(repo)
    talk = subprocess.Popen(["bash", "-c", '(exec -a "$1" sleep 300) & wait', "mend systemd --user here", f"{wt}/serve"],
                            start_new_session=True)
    try:
        r = run("teardown", "feat/w", cwd=root)
        assert r.returncode == 0 and talk.poll() is None, r.stderr   # it ends with its child
    finally:
        os.killpg(talk.pid, 9)
        talk.wait()


def test_teardown_checks_the_default_branch_when_the_recorded_base_is_gone(repo):
    # Fix a PR from another branch: start on its branch, push onto it, it merges and GitHub
    # deletes it. Fetching the recorded base now fails; teardown must still prove the merge.
    root, _ = repo
    git("push", "-q", "origin", "main:other", cwd=root)
    assert run("start", "fix", "--base", "other", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-fix"
    (wt / "fix.txt").write_text("x\n")
    git("add", "fix.txt", cwd=wt)
    git("commit", "-q", "-m", "fix", cwd=wt)
    git("push", "-q", "origin", "HEAD:other", cwd=wt)
    git("fetch", "-q", "origin", cwd=root)
    git("merge", "-q", "--no-ff", "-m", "merge", "origin/other", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    git("push", "-q", "origin", "--delete", "other", cwd=root)
    r = run("teardown", "feat/fix", cwd=root)
    assert r.returncode == 0, r.stderr
    assert "other is gone from origin" in r.stderr
    assert not wt.exists()
    assert last(r) == "pr-flow: teardown ok feat/fix"


def test_teardown_refuses_unmerged_work_when_the_recorded_base_is_gone(repo):
    root, _ = repo
    git("push", "-q", "origin", "main:other", cwd=root)
    assert run("start", "fix", "--base", "other", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-fix"
    (wt / "fix.txt").write_text("x\n")
    git("add", "fix.txt", cwd=wt)
    git("commit", "-q", "-m", "fix", cwd=wt)
    git("push", "-q", "origin", "--delete", "other", cwd=root)
    r = run("teardown", "feat/fix", cwd=root)
    assert r.returncode != 0
    assert "not merged into origin/main" in r.stderr
    assert wt.exists()


def fake_devc(tmp_path, rc=0):
    """A devc that logs its argv and whether the worktree still existed when it ran."""
    log = tmp_path / "devc.log"
    devc = tmp_path / "devc"
    devc.write_text(f"#!/bin/sh\n[ -d \"$2\" ] && s=present || s=gone\n"
                    f"echo \"$* $s\" >> '{log}'\necho 'devc: removed container abc'\n"
                    f"echo 'devc: boom' >&2\nexit {rc}\n")
    devc.chmod(0o755)
    return devc, log


def test_teardown_runs_devc_down_before_removing_the_worktree(repo, tmp_path):
    root, wt = merged_branch(repo)
    devc, log = fake_devc(tmp_path)
    r = run("teardown", "feat/w", cwd=root, env={"PR_FLOW_DEVC": str(devc)})
    assert r.returncode == 0, r.stderr
    assert log.read_text() == f"down {wt} present\n"
    assert "devc: removed container abc" in r.stdout
    assert not wt.exists()


def test_teardown_gives_devc_the_host_path_inside_a_dev_container(repo, tmp_path):
    # Inside a dev container the worktree path is the container's view; devc labels by host path.
    root, wt = merged_branch(repo)
    devc, log = fake_devc(tmp_path)
    host = tmp_path / "host" / root.name
    r = run("teardown", "feat/w", cwd=root, env={"PR_FLOW_DEVC": str(devc), "LOCAL_WORKSPACE_FOLDER": str(host)})
    assert r.returncode == 0, r.stderr
    assert log.read_text() == f"down {host / wt.relative_to(root)} gone\n"


def test_teardown_keeps_the_path_when_the_host_folder_is_another_checkout(repo, tmp_path):
    root, wt = merged_branch(repo)
    devc, log = fake_devc(tmp_path)
    r = run("teardown", "feat/w", cwd=root, env={"PR_FLOW_DEVC": str(devc), "LOCAL_WORKSPACE_FOLDER": "/elsewhere/other"})
    assert r.returncode == 0, r.stderr
    assert log.read_text() == f"down {wt} present\n"


def test_teardown_continues_when_devc_down_fails(repo, tmp_path):
    root, wt = merged_branch(repo)
    devc, _ = fake_devc(tmp_path, rc=1)
    r = run("teardown", "feat/w", cwd=root, env={"PR_FLOW_DEVC": str(devc)})
    assert r.returncode == 0, r.stderr
    assert "devc down" in r.stderr and "rc 1" in r.stderr and "devc: boom" in r.stderr
    assert not wt.exists()
    assert last(r) == "pr-flow: teardown ok feat/w"


def test_teardown_kills_a_hung_devc_and_its_children(repo, tmp_path):
    # A wedged docker daemon: devc's docker child never returns and holds devc's stdout.
    root, wt = merged_branch(repo)
    pidfile = tmp_path / "child.pid"
    devc = tmp_path / "devc"
    devc.write_text(f"#!/bin/sh\nsleep 600 &\necho $! > '{pidfile}'\nwait\n")
    devc.chmod(0o755)
    start = time.monotonic()
    r = run("teardown", "feat/w", cwd=root, env={"PR_FLOW_DEVC": str(devc), "PR_FLOW_DEVC_TIMEOUT": "1"})
    assert time.monotonic() - start < 30, "teardown waited on the hung devc"
    assert r.returncode == 0, r.stderr
    assert "timed out after 1s" in r.stderr
    assert not wt.exists()
    child = int(pidfile.read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(child, 0)


def test_teardown_without_devc_is_silent_about_it(repo):
    root, wt = merged_branch(repo)
    r = run("teardown", "feat/w", cwd=root)
    assert r.returncode == 0, r.stderr
    assert "devc" not in r.stderr
    assert not wt.exists()


def test_gc_dry_run_never_calls_devc(repo, tmp_path):
    root, wt = merged_branch(repo)
    devc, log = fake_devc(tmp_path)
    r = run("gc", "--dry-run", cwd=root, env={"PR_FLOW_DEVC": str(devc)}, replay={"merged_branches": ["feat/w"]})
    assert r.returncode == 0, r.stderr
    assert not log.exists() and wt.exists()


def test_teardown_from_a_shell_inside_the_worktree_refuses_and_names_the_command(repo):
    # Removing it would leave the caller's shell in a deleted directory.
    root, wt = merged_branch(repo)
    r = run("teardown", cwd=wt)
    assert r.returncode == 2 and wt.exists()
    assert f"cd {root} && pr-flow teardown feat/w" in r.stderr


def test_teardown_pointed_at_the_worktree_from_outside_it_removes_it(repo):
    root, wt = merged_branch(repo)
    r = run("-C", str(wt), "teardown", cwd=root)
    assert r.returncode == 0, r.stderr
    assert not wt.exists()


def test_teardown_from_main_without_branch_names_the_fix(repo):
    root, _ = repo
    r = run("teardown", cwd=root)
    assert r.returncode != 0
    assert "pr-flow teardown <branch>" in r.stderr


def test_teardown_refuses_dirty_worktree(repo):
    root, wt = merged_branch(repo)
    (wt / "dirty.txt").write_text("d\n")
    r = run("teardown", "feat/w", cwd=root)
    assert r.returncode == 2
    assert "dirty.txt" in r.stderr and wt.exists()


def test_teardown_survives_hand_deleted_worktree(repo):
    root, wt = merged_branch(repo)
    shutil.rmtree(wt)
    r = run("teardown", "feat/w", cwd=root)
    assert r.returncode == 0, r.stderr
    assert "feat/w" not in git("branch", "--list", cwd=root)
    assert "feat/w" not in git("worktree", "list", cwd=root)



def test_teardown_leaves_worktrees_it_cannot_see_alone(repo, tmp_path):
    # A devcontainer and its host share .git but see each other's worktree paths as missing;
    # tearing down one branch must not prune the other side's worktrees.
    root, _ = merged_branch(repo)
    assert run("start", "other", cwd=root).returncode == 0
    other = root / ".claude" / "worktrees" / "feat-other"
    hidden = tmp_path / "elsewhere"
    other.rename(hidden)
    r = run("teardown", "feat/w", cwd=root)
    assert r.returncode == 0, r.stderr
    hidden.rename(other)
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=other).strip() == "feat/other"


@pytest.mark.parametrize("args, rc", [(["teardown", "w"], 2), (["teardown", "w", "--discard"], 2), (["gc"], 0),
                                      (["gc", "--dry-run"], 0), (["watch", "7"], 0)])
def test_nothing_removes_a_worktree_of_the_other_side_of_a_dev_container(repo, args, rc):
    root, wt = merged_branch(repo)
    (wt / "unsaved.txt").write_text("x\n")
    head = git("rev-parse", "HEAD", cwd=wt)
    here = from_the_other_side(root)
    r = run(*args, cwd=here, replay={"merged_branches": ["feat/w"],
                                     "pr_view": [{**pr(state="MERGED", head=head), "headRefName": "feat/w"}]})
    assert r.returncode == rc and "dev container" in r.stderr, r.stderr + r.stdout
    assert "swept: feat/w" not in r.stdout and "would sweep: feat/w" not in r.stdout
    here.rename(root)
    assert git("status", "--porcelain", cwd=wt) == "?? unsaved.txt" and git("rev-parse", "feat/w", cwd=root) == head
    assert git("ls-remote", "origin", "feat/w", cwd=root)
    (wt / "unsaved.txt").unlink()
    assert run("teardown", "w", cwd=root).returncode == 0 and not wt.exists()


@pytest.mark.parametrize("args, rc", [(["teardown"], 2), (["teardown", "w", "--discard"], 2), (["gc"], 0), (["watch", "7"], 0),
                                      (["start", "w"], 2)])
def test_a_container_with_one_worktree_removes_neither_it_nor_the_others(repo, tmp_path, args, rc):
    # It has the clone's .git at the host's path, so git works in the one worktree, which is somewhere else there.
    root, wt = merged_branch(repo)
    assert run("start", "v", cwd=root).returncode == 0
    (wt / "unsaved.txt").write_text("x\n")
    head = git("rev-parse", "HEAD", cwd=wt)
    mounted = wt.rename(tmp_path / "mounted")
    hidden = wt.with_name("feat-v").rename(tmp_path / "hidden")
    (mounted / "sub").mkdir()
    r = run(*args, cwd=mounted / "sub", replay={"merged_branches": ["feat/w", "feat/v"],
                                                "pr_view": [{**pr(state="MERGED", head=head), "headRefName": "feat/w"}]})
    assert r.returncode == rc and f"feat/w is checked out in {mounted}, but" in r.stderr, r.stderr + r.stdout
    assert ("cannot tell whether the worktree of feat/v" in r.stderr) == (args == ["gc"])
    mounted.rename(wt), hidden.rename(wt.with_name("feat-v"))
    assert git("status", "--porcelain", cwd=wt) == "?? unsaved.txt" and git("status", "--porcelain", cwd=wt.with_name("feat-v")) == ""


def test_a_container_with_one_worktree_is_sent_to_the_other_side_and_not_to_a_repair(repo, tmp_path):
    # A repair there puts the container's path into the record, and on the host the worktree in use then looks deleted.
    root, wt = merged_branch(repo)
    r = run("teardown", cwd=wt.rename(tmp_path / "mounted"))
    assert r.returncode == 2 and "Run this command there, where git's record is right" in r.stderr and "worktree repair" not in r.stderr, r.stderr


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
def test_teardown_leaves_a_worktree_alone_that_it_may_not_read(repo):
    root, wt = merged_branch(repo)
    here = from_the_other_side(root)
    folder = here / wt.relative_to(root)
    folder.chmod(0)
    r = run("teardown", "w", cwd=here)
    folder.chmod(0o755)
    assert r.returncode == 2 and "cannot tell" in r.stderr and "Permission denied" in r.stderr, r.stderr
    assert git("branch", "--list", "feat/w", cwd=here) and str(wt) in git("worktree", "list", cwd=here)


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read everything")
@pytest.mark.parametrize("args, rc, says", [(["start", "w"], 2, "dev container"), (["teardown", "w"], 2, "dev container"),
                                            (["gc", "--dry-run"], 0, "dev container"), (["-C", "{wt}", "teardown"], 2, "Permission denied")])
def test_a_path_of_the_other_side_that_may_not_be_read_here(repo, args, rc, says):
    root, wt = merged_branch(repo)
    here = from_the_other_side(root)
    root.mkdir(mode=0)   # as /root is to the user of a container
    r = run(*(a.format(wt=wt) for a in args), cwd=here, replay={"merged_branches": ["feat/w"]})
    root.rmdir()
    assert r.returncode == rc and says in r.stderr and "Traceback" not in r.stderr, r.stderr


def test_the_way_out_when_the_side_that_made_the_worktree_is_gone_for_good(repo):
    root, wt = merged_branch(repo)
    (wt / "unsaved.txt").write_text("x\n")
    here = from_the_other_side(root)
    folder = here / wt.relative_to(root)
    said = run("teardown", "w", cwd=here).stderr
    way_out = said.split("is gone for good, or this clone was moved: look at what the folder holds, then git ")[1].split(", and run this again")[0]
    git(*way_out.split(), cwd=here)
    r = run("teardown", "w", cwd=here)
    assert r.returncode == 2 and "dirty" in r.stderr and "unsaved.txt" in r.stderr, r.stderr
    (folder / "unsaved.txt").unlink()
    assert run("teardown", "w", cwd=here).returncode == 0 and not folder.exists()


def test_teardown_goes_on_when_the_folder_belongs_to_another_worktree_now(repo):
    # Deleted by hand on the other side, and its path used again on this one.
    root, wt = merged_branch(repo)
    shutil.rmtree(wt)
    here = from_the_other_side(root)
    again = here / wt.relative_to(root)
    git("worktree", "add", "-q", "-b", "mine", str(again), cwd=here)
    r = run("teardown", "w", cwd=here)
    assert r.returncode == 0, r.stderr
    assert git("branch", "--list", "feat/w", cwd=here) == "" and git("rev-parse", "--abbrev-ref", "HEAD", cwd=again) == "mine"


def test_teardown_refuses_a_path_of_the_other_side(repo):
    root, wt = merged_branch(repo)
    here = from_the_other_side(root)
    r = run("-C", str(wt), "teardown", cwd=here)
    assert r.returncode == 2 and f"-C {wt}: No such file" in r.stderr and "Traceback" not in r.stderr
    assert git("branch", "--list", "feat/w", cwd=here)


def merged_branch_with_base(repo, base, name="d"):
    """Like merged_branch(), but the worktree's recorded base is `base` (not main) and the
    merge lands on origin/<base> instead of origin/main."""
    root, _ = repo
    git("branch", base, cwd=root)
    git("push", "-q", "origin", base, cwd=root)
    assert run("start", name, "--base", base, cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / f"feat-{name}"
    (wt / f"{name}.txt").write_text("x\n")
    git("add", f"{name}.txt", cwd=wt)
    git("commit", "-q", "-m", name, cwd=wt)
    git("push", "-q", "-u", "origin", f"feat/{name}", cwd=wt)
    git("fetch", "-q", "origin", cwd=root)
    git("switch", "-q", base, cwd=root)
    git("merge", "-q", "--no-ff", "-m", "merge", f"origin/feat/{name}", cwd=root)
    git("push", "-q", "origin", base, cwd=root)
    git("switch", "-q", "main", cwd=root)
    return root, wt


def test_teardown_uses_recorded_base(repo):
    root, wt = merged_branch_with_base(repo, "dev", "d")
    r = run("teardown", "feat/d", cwd=root)
    assert r.returncode == 0, r.stderr
    assert not wt.exists()
    assert "feat/d" not in git("branch", "--list", cwd=root)


def test_teardown_refuses_unmerged_branch(repo):
    root, _ = repo
    assert run("start", "u", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-u"
    (wt / "u.txt").write_text("u\n")
    git("add", "u.txt", cwd=wt)
    git("commit", "-q", "-m", "u", cwd=wt)
    r = run("teardown", "feat/u", cwd=root)
    assert r.returncode == 2
    assert "not merged" in r.stderr and wt.exists()


def test_watch_merge_merges_then_tears_down(repo):
    root, _ = repo
    assert run("start", "m", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-m"
    (wt / "m.txt").write_text("m\n")
    git("add", "m.txt", cwd=wt)
    git("commit", "-q", "-m", "m", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/m", cwd=wt)
    # Simulate GitHub's merge landing on origin/main before the post-merge poll.
    git("fetch", "-q", "origin", cwd=root)
    git("merge", "-q", "--no-ff", "-m", "merge", "origin/feat/m", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    head = git("rev-parse", "HEAD", cwd=wt)
    r = run("-C", str(wt), "watch", "--merge", cwd=root, replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch merged")
    assert not wt.exists()


def test_watch_merge_refuses_when_head_moved(repo):
    root, _ = repo
    assert run("start", "h", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-h"
    (wt / "h.txt").write_text("h\n")
    git("add", "h.txt", cwd=wt)
    git("commit", "-q", "-m", "h", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/h", cwd=wt)
    head = git("rev-parse", "HEAD", cwd=wt)
    r = run("watch", "--merge", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head), pr(checks=[check("SUCCESS")], head="h2")]})
    assert r.returncode == 2
    assert "head moved" in r.stderr
    assert wt.exists()
    calls = gh_calls(wt)
    merge_call = next(c for c in calls if c[:2] == ["pr", "merge"])
    assert "--match-head-commit" in merge_call
    assert merge_call[merge_call.index("--match-head-commit") + 1] == head


def test_watch_merge_reports_real_gh_failure(repo):
    root, _ = repo
    assert run("start", "mf", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-mf"
    (wt / "mf.txt").write_text("mf\n")
    git("add", "mf.txt", cwd=wt)
    git("commit", "-q", "-m", "mf", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/mf", cwd=wt)
    head = git("rev-parse", "HEAD", cwd=wt)
    r = run("watch", "--merge", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)], "merge_fails": True})
    assert r.returncode == 2
    assert "boom" in r.stderr
    assert wt.exists()


def test_watch_without_merge_never_calls_merge(repo):
    root, _ = repo
    assert run("start", "n", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-n"
    r = run("watch", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")])]})
    assert r.returncode == 0
    calls = gh_calls(wt)
    assert not any(c[:2] == ["pr", "merge"] for c in calls)


def test_gc_sweeps_only_merged(repo):
    root, wt_w = merged_branch(repo, "w")
    assert run("start", "keep", cwd=root).returncode == 0
    wt_keep = root / ".claude" / "worktrees" / "feat-keep"
    r = run("gc", cwd=root, replay={"merged_branches": ["feat/w"]})
    assert r.returncode == 0, r.stderr
    assert not wt_w.exists() and wt_keep.exists()
    assert "feat/keep" in r.stdout


def test_gc_dry_run_reports_without_removing(repo):
    root, wt_w = merged_branch(repo, "w")
    r = run("gc", "--dry-run", cwd=root, replay={"merged_branches": ["feat/w"]})
    assert r.returncode == 0, r.stderr
    assert "would remove" in r.stdout
    assert "would sweep: feat/w" in r.stdout
    assert wt_w.exists()
    assert last(r) == "pr-flow: gc dry-run 1 would-sweep"


def test_gc_protects_a_worktree_on_a_protected_branch(repo):
    root, _ = repo
    wt = root.parent / "release-wt"
    git("worktree", "add", "--detach", str(wt), cwd=root)
    git("switch", "-c", "release", cwd=wt)
    r = run("gc", cwd=root, replay={"merged_branches": ["release"]})
    assert r.returncode == 0, r.stderr
    assert wt.exists()
    assert "kept:  release" in r.stdout
    assert "protected" in r.stderr


def test_watch_merge_tolerates_post_merge_read_lag(repo):
    root, _ = repo
    assert run("start", "lag", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-lag"
    (wt / "l.txt").write_text("l\n")
    git("add", "l.txt", cwd=wt)
    git("commit", "-q", "-m", "l", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/lag", cwd=wt)
    git("fetch", "-q", "origin", cwd=root)
    git("merge", "-q", "--no-ff", "-m", "merge", "origin/feat/lag", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    head = git("rev-parse", "HEAD", cwd=wt)
    r = run("-C", str(wt), "watch", "--merge", cwd=root,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)], "merge_lag": 3})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch merged")
    assert not wt.exists()


def queued(entry=None, auto=False):
    return {"state": "OPEN", "isInMergeQueue": bool(entry), "mergeQueueEntry": entry and {"state": entry},
            "autoMergeRequest": {"enabledAt": "t"} if auto else None}


@pytest.mark.parametrize("queue, timeout, rc, out", [
    ([queued("AWAITING_CHECKS"), queued("MERGEABLE"), {"state": "MERGED"}], "3600", 0,
     "in the merge queue (AWAITING_CHECKS)"),
    ([queued(auto=True), {"state": "MERGED"}], "3600", 0, "in the merge queue (AUTO_MERGE)"),
    ([queued("QUEUED")], "0", 14, "still waiting in the merge queue"),
    ([queued("UNMERGEABLE")], "3600", 2, "UNMERGEABLE"),
    ([queued()], "3600", 2, "after 5 reads"),
    # One failed read of the queue is not the queue letting go of the PR.
    ([queued("QUEUED"), {"__fail__": True}, queued("QUEUED"), {"state": "MERGED"}], "3600", 0,
     "could not read the merge queue state"),
    ([queued("QUEUED"), {"__fail__": True}], "3600", 2, "5 times in a row"),
])
def test_watch_merge_waits_while_the_pr_is_in_a_merge_queue(repo, queue, timeout, rc, out):
    root, wt = merged_branch(repo, "mq")
    head = git("rev-parse", "HEAD", cwd=wt)
    r = run("-C", str(wt), "watch", "--merge", "--timeout", timeout, cwd=root,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)], "merge_lag": 8, "merge_queue": queue})
    assert r.returncode == rc, r.stderr
    assert out in r.stdout + r.stderr
    assert wt.exists() == (rc != 0)


@pytest.mark.parametrize("on_origin, rc", [(False, 0), (True, 2)])
def test_teardown_of_a_branch_already_torn_down_is_ok(repo, on_origin, rc):
    # `watch --merge` tore it down on merge; a teardown after it must not call the PR unmerged,
    # but a branch origin still has is not proven merged by anything local.
    root, _ = merged_branch(repo)
    assert run("teardown", "feat/w", cwd=root).returncode == 0
    if on_origin:
        git("push", "-q", "origin", "HEAD:refs/heads/feat/w", cwd=root)
    r = run("teardown", "feat/w", cwd=root, replay={})
    assert r.returncode == rc, r.stderr
    assert ("already torn down" in r.stderr) == (rc == 0)


def unpushed_e2e_branch(repo, conflict=False):
    """A PR branch with main merged in locally for an e2e run, never pushed: its only commit
    origin lacks is that merge, hand-resolved when `conflict`."""
    root, _ = repo
    pushed_pr_branch(repo, "pr", ["f.txt"])
    (root / ("f.txt" if conflict else "m.txt")).write_text("main\n")
    git("add", "-A", cwd=root)
    git("commit", "-q", "-m", "main moves on", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    assert run("start", "e2e", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-e2e"
    git("reset", "-q", "--hard", "origin/feat/pr", cwd=wt)
    subprocess.run(["git", "merge", "-q", "--no-edit", "origin/main"], cwd=wt, capture_output=True)
    if conflict:
        (wt / "f.txt").write_text("resolved by hand\n")
        git("add", "f.txt", cwd=wt)
        git("commit", "-q", "--no-edit", cwd=wt)
    return root, wt


@pytest.mark.parametrize("conflict, local_commit, rc", [
    (False, False, 0),  # a clean local merge of two pushed heads holds nothing new
    (True, False, 2),   # a hand-resolved conflict exists nowhere else
    (False, True, 2),   # nor does a commit made on top
])
def test_teardown_of_an_unpushed_branch_needs_every_commit_on_origin(repo, conflict, local_commit, rc):
    root, wt = unpushed_e2e_branch(repo, conflict)
    if local_commit:
        (wt / "local.txt").write_text("x\n")
        git("add", "local.txt", cwd=wt)
        git("commit", "-q", "-m", "local only", cwd=wt)
    r = run("teardown", "feat/e2e", cwd=root, replay={})
    assert r.returncode == rc, r.stderr
    assert wt.exists() == bool(rc)
    if rc:
        assert "not merged" in r.stderr


def test_teardown_never_counts_a_pushed_unmerged_branch_as_held_by_origin(repo):
    # Its commits are on origin only as the branch itself, which teardown would delete.
    root, _ = repo
    wt, _ = pushed_pr_branch(repo, "pushed", ["p.txt"])
    r = run("teardown", "feat/pushed", cwd=root, replay={})
    assert r.returncode == 2 and wt.exists()


def squash_merged_branch(repo, name="sq"):
    """Start, commit, push; then land the change on origin/main as a NEW commit (what GitHub's
    squash and rebase merges do) so the branch head is never an ancestor of the base."""
    root, _ = repo
    assert run("start", name, cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / f"feat-{name}"
    (wt / f"{name}.txt").write_text("x\n")
    git("add", f"{name}.txt", cwd=wt)
    git("commit", "-q", "-m", name, cwd=wt)
    git("push", "-q", "-u", "origin", f"feat/{name}", cwd=wt)
    (root / f"{name}.txt").write_text("x\n")
    git("add", f"{name}.txt", cwd=root)
    git("commit", "-q", "-m", f"squash {name}", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    return root, wt


def test_teardown_accepts_squash_merged_pr(repo):
    root, wt = squash_merged_branch(repo)
    r = run("teardown", "feat/sq", cwd=root, replay={"merged_branches": ["feat/sq"]})
    assert r.returncode == 0, r.stderr
    assert not wt.exists()
    assert "feat/sq" not in git("branch", "--list", cwd=root)


def test_teardown_still_refuses_when_github_says_not_merged(repo):
    root, wt = squash_merged_branch(repo, "sq2")
    r = run("teardown", "feat/sq2", cwd=root, replay={"merged_branches": []})
    assert r.returncode == 2
    assert "not merged" in r.stderr and wt.exists()


def test_gc_sweeps_squash_merged_worktree(repo):
    root, wt = squash_merged_branch(repo, "sq3")
    r = run("gc", cwd=root, replay={"merged_branches": ["feat/sq3"]})
    assert r.returncode == 0, r.stderr
    assert not wt.exists()
    assert "swept: feat/sq3" in r.stdout


def test_gc_dry_run_names_the_remote_delete(repo):
    root, wt = merged_branch(repo, "dr")
    r = run("gc", "--dry-run", cwd=root, replay={"merged_branches": ["feat/dr"]})
    assert r.returncode == 0, r.stderr
    assert "origin/feat/dr" in r.stdout and wt.exists()


@pytest.mark.parametrize("allowed, flag", [(["merge", "squash", "rebase"], "--merge"), (["rebase"], "--rebase")])
def test_watch_merge_failure_names_the_real_causes(repo, allowed, flag):
    root, _ = repo
    assert run("start", "mc", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-mc"
    (wt / "mc.txt").write_text("mc\n")
    git("add", "mc.txt", cwd=wt)
    git("commit", "-q", "-m", "mc", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/mc", cwd=wt)
    head = git("rev-parse", "HEAD", cwd=wt)
    r = run("watch", "--merge", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)],
                                                "merge_fails": True, "merge_methods": allowed})
    assert r.returncode == 2
    assert "boom" in r.stderr and f"{flag} refused" in r.stderr and "branch-protection" in r.stderr


def pushed_pr_branch(repo, name, files):
    """Start, commit `files` (relative paths), push; return (worktree, head sha)."""
    root, _ = repo
    assert run("start", name, cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / f"feat-{name}"
    for rel in files:
        (wt / rel).parent.mkdir(parents=True, exist_ok=True)
        (wt / rel).write_text("x\n")
        git("add", rel, cwd=wt)
    git("commit", "-q", "-m", name, cwd=wt)
    git("push", "-q", "-u", "origin", f"feat/{name}", cwd=wt)
    return wt, git("rev-parse", "HEAD", cwd=wt)


def merge_calls(wt):
    return [c for c in gh_calls(wt) if c[:2] == ["pr", "merge"]]


def test_merge_if_only_merges_when_every_path_is_under_prefix(repo):
    wt, head = pushed_pr_branch(repo, "wo", [".wiki/a.md", ".wiki/index.md"])
    r = run("watch", "--merge-if-only", ".wiki/", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch merged")


def test_merge_if_only_leaves_a_mixed_pr_green_and_unmerged(repo):
    wt, head = pushed_pr_branch(repo, "mx", [".wiki/a.md", "code.py"])
    r = run("watch", "--merge-if-only", ".wiki", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch green")
    assert "outside .wiki" in r.stdout and "code.py" in r.stdout
    assert merge_calls(wt) == [] and wt.exists()


def test_merge_if_only_does_not_match_a_lookalike_directory(repo):
    wt, head = pushed_pr_branch(repo, "lk", [".wikiish/a.md"])
    r = run("watch", "--merge-if-only", ".wiki", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert last(r).startswith("pr-flow: watch green")
    assert merge_calls(wt) == []


def test_merge_if_only_accepts_several_prefixes_and_exact_files(repo):
    wt, head = pushed_pr_branch(repo, "pin", ["agents/modules.tsv", "dsh/profiles/web/plugins.json"])
    r = run("watch", "--merge-if-only", "agents/modules.tsv", "--merge-if-only", "dsh/profiles/",
            cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch merged")


def test_merge_if_only_exact_file_does_not_match_a_lookalike_file(repo):
    wt, head = pushed_pr_branch(repo, "lf", ["agents/modules.tsv.bak"])
    r = run("watch", "--merge-if-only", "agents/modules.tsv", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert last(r).startswith("pr-flow: watch green")
    assert merge_calls(wt) == []


def mark_deploys_on_merge(root, line="production stack via the CI webhook"):
    """Land .agents/deploys-on-merge on origin/main from the main checkout."""
    (root / ".agents").mkdir(exist_ok=True)
    (root / ".agents" / "deploys-on-merge").write_text(line + "\n")
    git("add", ".agents/deploys-on-merge", cwd=root)
    git("commit", "-q", "-m", "marker", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)


def test_merge_if_only_never_merges_a_repo_whose_base_deploys_on_merge(repo):
    # The marker lands on the base after the branch was cut, so the worktree does not have it.
    wt, head = pushed_pr_branch(repo, "dep", [".wiki/a.md"])
    mark_deploys_on_merge(repo[0])
    assert not (wt / ".agents" / "deploys-on-merge").exists()
    r = run("watch", "--merge-if-only", ".wiki/", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch green")
    assert "deploys on merge" in r.stdout and "production stack via the CI webhook" in r.stdout
    assert "explicit go" in r.stdout
    assert merge_calls(wt) == [] and wt.exists()


def test_merge_if_only_honors_a_marker_the_pr_itself_adds(repo):
    wt, head = pushed_pr_branch(repo, "depadd", [".wiki/a.md", ".agents/deploys-on-merge"])
    r = run("watch", "--merge-if-only", ".wiki/", "--merge-if-only", ".agents/", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert last(r).startswith("pr-flow: watch green") and "deploys on merge" in r.stdout
    assert merge_calls(wt) == []


def test_merge_if_only_leaves_a_draft_in_a_deploying_repo_as_draft(repo):
    root, _ = repo
    mark_deploys_on_merge(root)
    wt, head = pushed_pr_branch(repo, "depdraft", [".wiki/a.md"])
    r = run("-C", str(wt), "watch", "--merge-if-only", ".wiki/", cwd=root,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head, isDraft=True)]})
    assert not any(c[:2] == ["pr", "ready"] for c in gh_calls(root))
    assert merge_calls(root) == []


def test_explicit_merge_still_merges_a_repo_that_deploys_on_merge(repo):
    root, _ = repo
    mark_deploys_on_merge(root)
    wt, head = pushed_pr_branch(repo, "depgo", [".wiki/a.md"])
    r = run("watch", "--merge", cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch merged")


def stacked_pr(repo, **view):
    """A PR on feat/a, opened from a worktree of `start --base feat/a`; return (worktree, its view)."""
    root, _ = repo
    pushed_pr_branch(repo, "a", ["a.py"])
    assert run("start", "b", "--base", "feat/a", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-b"
    (wt / "b.py").write_text("x\n")
    git("add", "b.py", cwd=wt)
    git("commit", "-q", "-m", "b", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/b", cwd=wt)
    return wt, dict(pr(checks=[check("SUCCESS")], head=git("rev-parse", "HEAD", cwd=wt), **view), baseRefName="feat/a")


@pytest.mark.parametrize("flags, into", [(["--merge"], "main"), (["--merge-if-only", "b.py"], "main"),
                                         (["--merge", "--into", "dev"], "dev")])
def test_merge_stops_at_a_base_that_nobody_named(repo, flags, into):
    # The base that `start --base` recorded says where the branch was cut, not that a merge into it is meant.
    wt, view = stacked_pr(repo, isDraft=True)
    r = run("watch", *flags, cwd=wt, replay={"pr_view": [view]})
    assert r.returncode == 17, r.stdout + r.stderr
    assert last(r) == "pr-flow: watch other-base https://github.com/o/r/pull/7"
    assert f"not {into}" in r.stdout and "--into feat/a" in r.stdout and f"--base {into}" in r.stdout
    assert merge_calls(wt) == [] and not any(c[:2] == ["pr", "ready"] for c in gh_calls(wt)) and wt.exists()


def test_merge_stops_at_a_pr_that_is_retargeted_while_it_waits(repo):
    wt, view = stacked_pr(repo)
    running = dict(view, baseRefName="main", statusCheckRollup=[check("", "IN_PROGRESS")])
    r = run("watch", "--merge", "--interval", "0", cwd=wt, replay={"pr_view": [running, view]})
    assert r.returncode == 17 and "next poll" in r.stderr and merge_calls(wt) == [], r.stdout + r.stderr


def test_merge_into_a_named_base_or_the_default_branch_of_the_prs_own_repo(repo):
    wt, view = stacked_pr(repo)
    r = run("watch", "--merge", "--into", "feat/a", cwd=wt, replay={"pr_view": [view]})
    assert last(r).startswith("pr-flow: watch merged"), r.stdout + r.stderr
    wt, head = pushed_pr_branch(repo, "d", ["d.py"])
    view = dict(pr(checks=[check("SUCCESS")], head=head), baseRefName="dev")
    r = run("watch", "--merge", "--interval", "0", cwd=wt,
            replay={"pr_view": [view], "default_branch": "dev", "default_branch_fails": 2})
    assert last(r).startswith("pr-flow: watch merged") and "poll failed (2 consecutive)" in r.stderr, r.stdout + r.stderr
    assert all("o/r" in c for c in gh_calls(wt) if "defaultBranchRef" in c)


def test_a_base_nobody_named_only_stops_a_merge(repo):
    wt, view = stacked_pr(repo)
    assert last(run("watch", cwd=wt, replay={"pr_view": [view]})).startswith("pr-flow: watch green")
    assert run("watch", "--merge", cwd=wt, replay={"pr_view": [dict(view, state="CLOSED")]}).returncode == 13
    r = run("watch", "--into", "feat/a", cwd=wt, replay={"pr_view": [view]})
    assert r.returncode == 2 and "--merge" in r.stderr


@pytest.mark.parametrize("state", ["OPEN", "MERGED"])
def test_a_merge_that_the_base_does_not_have_is_not_landed_and_keeps_the_worktree(repo, state):
    root, _ = repo
    wt, head = pushed_pr_branch(repo, "w", ["w.py"])   # on origin, as its own branch only
    r = run("-C", str(wt), "watch", "--merge", cwd=root,
            replay={"pr_view": [pr(state=state, checks=[check("SUCCESS")], head=head)], "merge_commit": head})
    assert r.returncode == 18 and last(r) == "pr-flow: watch not-landed https://github.com/o/r/pull/7", r.stdout + r.stderr
    assert f"main does not have the commit it became ({head[:12]})" in r.stdout and wt.exists()
    assert "run this again" in r.stdout and "squash-merged" not in r.stdout


def test_a_pr_that_merged_into_another_base_earlier_is_not_landed(repo):
    root, _ = repo
    wt, view = stacked_pr(repo)
    git("push", "-q", "origin", "feat/b:feat/a", cwd=wt)
    view = dict(view, state="MERGED")
    r = run("-C", str(wt), "watch", "--merge", cwd=root, replay={"pr_view": [view], "merge_commit": view["headRefOid"]})
    assert last(r).startswith("pr-flow: watch not-landed") and "merged this PR into feat/a" in r.stdout and wt.exists(), r.stdout + r.stderr
    assert "merge feat/a, or take its commits to a new branch" in r.stdout and "run this again" not in r.stdout
    r = run("-C", str(wt), "watch", "--merge", "--into", "feat/a", cwd=root,
            replay={"pr_view": [view], "merge_commit": view["headRefOid"]})
    assert last(r).startswith("pr-flow: watch merged") and not wt.exists(), r.stdout + r.stderr


def test_a_plain_watch_names_the_branch_that_a_pr_merged_into(repo):
    root, _ = repo
    wt, view = stacked_pr(repo)
    r = run("-C", str(wt), "watch", cwd=root, replay={"pr_view": [dict(view, state="MERGED")]})
    assert last(r).startswith("pr-flow: watch merged") and "merged into feat/a" in r.stdout and not wt.exists(), r.stdout + r.stderr


def test_a_landed_merge_names_its_commit(repo):
    root, _ = repo
    wt, head = pushed_pr_branch(repo, "w", ["w.py"])
    git("push", "-q", "origin", "feat/w:main", cwd=wt)
    r = run("-C", str(wt), "watch", "--merge", cwd=root,
            replay={"pr_view": [pr(state="MERGED", head=head)], "merge_commit": head})
    assert last(r).startswith("pr-flow: watch merged") and f"on main as {head}" in r.stdout, r.stdout + r.stderr
    assert any(f"repos/o/r/compare/main...{head}" in a for c in gh_calls(root) for a in c)


@pytest.mark.parametrize("fails, rc", [(4, 0), (5, 18)])
def test_a_merge_that_github_cannot_place_is_asked_about_again_and_never_called_landed(repo, fails, rc):
    root, _ = repo
    wt, head = pushed_pr_branch(repo, "w", ["w.py"])
    view = pr(checks=[check("SUCCESS")], head=head)
    r = run("-C", str(wt), "watch", "--merge", cwd=root, replay={"pr_view": [view], "compare_fails": {".status": fails}})
    assert r.returncode == rc and wt.exists() == bool(rc), r.stdout + r.stderr
    if rc:
        assert "did not say whether main has it" in r.stdout and "run this again" in r.stdout
        r = run("-C", str(wt), "watch", "--merge", cwd=root, replay={"pr_view": [dict(view, state="MERGED")]})
        assert last(r).startswith("pr-flow: watch merged") and not wt.exists(), r.stdout + r.stderr


def train(repo, **view):
    """A PR that holds feat/a, the branch of the open PR 8, and that GitHub still lists at its commit before that. 9 is apart
    from it, 10 is at the same commit, as a backport is, and 11 is stacked on it. Return (worktree, what the fake gh answers)."""
    root, _ = repo
    _, below = pushed_pr_branch(repo, "a", ["a.py"])
    _, apart = pushed_pr_branch(repo, "c", ["c.py"])
    wt, old = pushed_pr_branch(repo, "w", ["w.py"])
    git("merge", "-q", "--no-edit", "feat/a", cwd=wt)
    git("push", "-q", "origin", "HEAD", cwd=wt)
    head = git("rev-parse", "HEAD", cwd=wt)
    above = git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "above", cwd=wt)
    git("push", "-q", "origin", f"{above}:refs/heads/feat/above", cwd=wt)
    opened = [{"number": n, "url": f"https://github.com/o/r/pull/{n}", "title": f"t{n}", "headRefOid": sha}
              for n, sha in ((7, old), (8, below), (9, apart), (10, head), (11, above))]
    return wt, {"pr_view": [pr(checks=[check("SUCCESS")], head=head, **view)], "open_prs": opened}


@pytest.mark.parametrize("flags", [["--merge"], ["--merge-if-only", "a.py", "--merge-if-only", "w.py"], ["--merge", "--with", "9"]])
def test_merge_stops_at_open_prs_that_it_would_bring_along(repo, flags):
    wt, replay = train(repo, isDraft=True)
    r = run("watch", *flags, cwd=wt, replay=replay)
    assert r.returncode == 19 and last(r) == "pr-flow: watch brings-others https://github.com/o/r/pull/7", r.stdout + r.stderr
    assert "also lands https://github.com/o/r/pull/8 (t8)" in r.stdout and "add --with 8 to the merge" in r.stdout
    assert not any(f"pull/{n} " in r.stdout for n in (9, 10, 11))
    assert merge_calls(wt) == [] and not any(c[:2] == ["pr", "ready"] for c in gh_calls(wt)) and wt.exists()


@pytest.mark.parametrize("named", [["--with", "8", "9"], ["--with", "https://github.com/o/r/pull/8", "--with", "9"]])
def test_merge_brings_along_the_open_prs_that_with_names(repo, named):
    wt, replay = train(repo, isDraft=True)
    r = run("watch", "--merge", *named, cwd=wt, replay=replay)
    assert last(r).startswith("pr-flow: watch merged") and "also lands https://github.com/o/r/pull/8" in r.stdout, r.stdout + r.stderr
    assert not any(c[:3] == ["pr", "view", "9"] for c in gh_calls(wt))   # 9 is no PR to watch


def test_merge_stops_at_what_it_would_bring_along_before_ci_is_done(repo):
    wt, replay = train(repo)
    running = dict(replay["pr_view"][0], statusCheckRollup=[check("", "IN_PROGRESS")])
    r = run("watch", "--merge", "--timeout", "1", cwd=wt, replay={**replay, "pr_view": [running]})
    assert r.returncode == 19 and "next poll" not in r.stderr, r.stdout + r.stderr


def test_merge_looks_again_for_prs_that_were_opened_while_ci_ran(repo):
    wt, replay = train(repo)
    r = run("watch", "--merge", cwd=wt, replay={**replay, "open_prs": [[replay["open_prs"][0]], replay["open_prs"]]})
    assert r.returncode == 19 and merge_calls(wt) == [], r.stdout + r.stderr


def test_merge_does_not_go_on_without_knowing_what_it_would_bring_along(repo):
    wt, replay = train(repo)
    r = run("watch", "--merge", cwd=wt, replay={**replay, "compare_fails": {".commits[].sha": 1}})
    assert r.returncode == 2 and "not merged" in r.stderr and merge_calls(wt) == [], r.stdout + r.stderr


def test_a_plain_green_names_what_a_merge_would_bring_along(repo):
    # Where a session reads what it has to ask the user.
    wt, replay = train(repo)
    r = run("watch", cwd=wt, replay=replay)
    assert last(r).startswith("pr-flow: watch green") and "also lands https://github.com/o/r/pull/8 (t8)" in r.stdout, r.stdout
    assert "--with 8" in r.stdout
    r = run("watch", cwd=wt, replay={**replay, "compare_fails": {".commits[].sha": 1}})
    assert last(r).startswith("pr-flow: watch green") and "could not" in r.stderr, r.stdout + r.stderr
    r = run("watch", "--with", "8", cwd=wt, replay=replay)
    assert r.returncode == 2 and "--merge" in r.stderr


def test_merge_and_merge_if_only_are_exclusive(repo):
    root, _ = repo
    r = run("watch", "--merge", "--merge-if-only", ".wiki/", cwd=root)
    assert r.returncode == 2 and "not allowed with" in r.stderr


def test_teardown_refuses_reused_branch_with_older_merged_pr_sha(repo):
    root, wt = squash_merged_branch(repo, "reuse1")
    r = run("teardown", "feat/reuse1", cwd=root,
            replay={"prs_by_head": {"feat/reuse1": [{"state": "MERGED", "headRefOid": "0" * 40}]}})
    assert r.returncode == 2
    assert "not merged" in r.stderr and wt.exists()


def test_teardown_refuses_when_open_pr_exists_alongside_merged_pr(repo):
    root, wt = squash_merged_branch(repo, "reuse2")
    sha = git("rev-parse", "refs/heads/feat/reuse2", cwd=root)
    r = run("teardown", "feat/reuse2", cwd=root,
            replay={"prs_by_head": {"feat/reuse2": [
                {"state": "MERGED", "headRefOid": sha},
                {"state": "OPEN", "headRefOid": sha},
            ]}})
    assert r.returncode == 2
    assert "not merged" in r.stderr and wt.exists()


def test_teardown_refuses_detached_head_without_branch_arg(repo):
    root, wt = merged_branch(repo, "det")
    git("checkout", "-q", "--detach", cwd=wt)
    r = run("teardown", cwd=wt)
    assert r.returncode == 2
    assert "detached" in r.stderr and wt.exists()


def test_gc_keeps_the_worktree_the_callers_shell_is_in_and_names_the_teardown(repo):
    root, wt = merged_branch(repo, "gcself")
    r = run("gc", cwd=wt, replay={"merged_branches": ["feat/gcself"]})
    assert r.returncode == 0, r.stderr
    assert wt.exists() and "kept:  feat/gcself" in r.stdout
    assert f"cd {root} && pr-flow teardown feat/gcself" in r.stderr


def test_gc_pointed_at_a_worktree_from_outside_it_sweeps_it(repo):
    root, wt = merged_branch(repo, "gcself")
    r = run("-C", str(wt), "gc", cwd=root, replay={"merged_branches": ["feat/gcself"]})
    assert r.returncode == 0, r.stderr
    assert not wt.exists() and "swept: feat/gcself" in r.stdout


def test_watch_merge_recovers_from_transient_post_merge_poll_errors(repo):
    root, _ = repo
    assert run("start", "lagerr", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-lagerr"
    (wt / "l.txt").write_text("l\n")
    git("add", "l.txt", cwd=wt)
    git("commit", "-q", "-m", "l", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/lagerr", cwd=wt)
    head = git("rev-parse", "HEAD", cwd=wt)
    r = run("-C", str(wt), "watch", "--merge", cwd=root,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)], "merge_lag_fail": 2})
    assert r.returncode == 0, r.stderr
    assert "post-merge read failed" in r.stderr
    assert last(r).startswith("pr-flow: watch merged")
    assert not wt.exists()


def test_merge_if_only_handles_non_ascii_filenames(repo):
    wt, head = pushed_pr_branch(repo, "utf8", [".wiki/café.md"])
    r = run("watch", "--merge-if-only", ".wiki/", cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert r.returncode == 0, r.stderr
    assert last(r).startswith("pr-flow: watch merged")


def squash_merged_after_github_moved_the_head(repo, name):
    """A worktree whose PR GitHub advanced by one commit (Update branch) and then squash-merged:
    the merged head is a descendant of the local tip and nothing is an ancestor of origin/main."""
    root, _ = repo
    assert run("start", name, cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / f"feat-{name}"
    (wt / "a.txt").write_text("a\n")
    git("add", "a.txt", cwd=wt)
    git("commit", "-q", "-m", "a", cwd=wt)
    git("commit", "-q", "--allow-empty", "-m", "Update branch", cwd=wt)
    pr_head = git("rev-parse", "HEAD", cwd=wt)
    git("reset", "-q", "--hard", "HEAD~1", cwd=wt)
    return root, wt, {"prs_by_head": {f"feat/{name}": [{"state": "MERGED", "headRefOid": pr_head}]}}


def test_teardown_accepts_a_merged_pr_whose_head_moved_past_the_local_tip(repo):
    root, wt, replay = squash_merged_after_github_moved_the_head(repo, "upd")
    r = run("teardown", "feat/upd", cwd=root, replay=replay)
    assert r.returncode == 0, r.stderr
    assert not wt.exists()


def test_gc_sweeps_a_merged_pr_whose_head_moved_past_the_local_tip(repo):
    root, wt, replay = squash_merged_after_github_moved_the_head(repo, "upd")
    r = run("gc", cwd=root, replay=replay)
    assert r.returncode == 0, r.stderr
    assert not wt.exists()


def test_teardown_refuses_local_commits_the_merged_pr_head_lacks(repo):
    root, wt, replay = squash_merged_after_github_moved_the_head(repo, "extra")
    (wt / "b.txt").write_text("b\n")
    git("add", "b.txt", cwd=wt)
    git("commit", "-q", "-m", "local only", cwd=wt)
    r = run("teardown", "feat/extra", cwd=root, replay=replay)
    assert r.returncode == 2
    assert "not merged" in r.stderr and wt.exists()


def test_teardown_fetches_a_merged_pr_head_it_does_not_have_locally(repo, tmp_path):
    root, origin = repo
    assert run("start", "remote", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-remote"
    (wt / "a.txt").write_text("a\n")
    git("add", "a.txt", cwd=wt)
    git("commit", "-q", "-m", "a", cwd=wt)
    git("push", "-q", "-u", "origin", "feat/remote", cwd=wt)
    # GitHub's Update branch: a commit on the PR head that this clone never fetched.
    other = tmp_path / "other"
    git("clone", "-q", "-b", "feat/remote", str(origin), str(other), cwd=tmp_path)
    git("-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "Update branch",
        cwd=other)
    git("push", "-q", "origin", "feat/remote", cwd=other)
    pr_head = git("rev-parse", "HEAD", cwd=other)
    r = run("teardown", "feat/remote", cwd=root,
            replay={"prs_by_head": {"feat/remote": [{"state": "MERGED", "headRefOid": pr_head}]}})
    assert r.returncode == 0, r.stderr
    assert not wt.exists()


def test_teardown_does_not_count_a_ds_store_as_a_dirty_worktree(repo):
    root, wt = merged_branch(repo)
    (wt / ".DS_Store").write_bytes(b"\0")
    r = run("teardown", "feat/w", cwd=root)
    assert r.returncode == 0, r.stderr
    assert not wt.exists()


def test_teardown_takes_the_slug_start_was_given(repo):
    root, wt = merged_branch(repo)
    r = run("teardown", "w", cwd=root)
    assert r.returncode == 0, r.stderr
    assert not wt.exists()


def test_teardown_keeps_the_remote_branch_that_open_prs_are_stacked_on(repo):
    # GitHub closes a PR when its base branch is deleted by a push.
    root, wt = merged_branch(repo)
    r = run("teardown", "feat/w", cwd=root, replay={"stacked": {"feat/w": ["https://github.com/o/r/pull/9"]}})
    assert r.returncode == 0, r.stderr
    assert not wt.exists()
    assert git("ls-remote", "origin", "refs/heads/feat/w", cwd=root)
    assert "kept origin/feat/w" in r.stderr and "https://github.com/o/r/pull/9" in r.stderr
    assert "gh pr edit <url> --base main" in r.stderr and "git push origin --delete feat/w" in r.stderr


def test_teardown_deletes_the_remote_branch_when_nothing_is_stacked_on_it(repo):
    root, _ = merged_branch(repo)
    r = run("teardown", "feat/w", cwd=root, replay={})
    assert r.returncode == 0, r.stderr
    assert not git("ls-remote", "origin", "refs/heads/feat/w", cwd=root)


def test_teardown_never_stops_the_process_tree_it_runs_in(repo, tmp_path):
    # `timeout 3600 pr-flow -C <worktree> watch --merge`, detached: the wrapper has parent pid 1 and
    # names the worktree, and pr-flow is its child. A fake `ps` reports the shell that launches
    # pr-flow here as exactly that.
    from pr_flow_testlib import SCRIPT, _base_env
    import sys
    root, wt = merged_branch(repo)
    real_ps = shutil.which("ps")
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    (fake_bin / "ps").write_text(
        "#!/bin/sh\n"
        f"shell=$({real_ps} -o ppid= -p $PPID | tr -d ' ')\n"
        f"echo \"$shell 1 timeout 3600 pr-flow -C {wt} watch --merge\"\n"
        "echo \"$PPID $shell python pr-flow.py\"\n")
    (fake_bin / "ps").chmod(0o755)
    env = dict(_base_env(), PATH=f"{fake_bin}{os.pathsep}{os.environ['PATH']}")
    r = subprocess.run(["bash", "-c", f'"{sys.executable}" "{SCRIPT}" teardown feat/w; echo "after rc=$?"'],
                       cwd=root, env=env, text=True, capture_output=True)
    assert "after rc=0" in r.stdout, r.stdout + r.stderr
    assert "pr-flow: teardown ok feat/w" in r.stdout and not wt.exists()


def test_teardown_is_quiet_when_the_remote_branch_is_already_deleted(repo):
    # GitHub's "delete branch on merge" got there first: the common case, not a warning.
    root, _ = merged_branch(repo)
    git("push", "-q", "origin", "--delete", "feat/w", cwd=root)
    r = run("teardown", "feat/w", cwd=root, replay={"merged_branches": ["feat/w"]})
    assert r.returncode == 0, r.stderr
    assert "remote branch" not in r.stderr


def test_teardown_says_why_a_remote_branch_could_not_be_deleted(repo):
    root, origin = repo
    merged_branch(repo)
    hook = origin / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho deletes are locked >&2\nexit 1\n")
    hook.chmod(0o755)
    r = run("teardown", "feat/w", cwd=root, replay={})
    assert r.returncode == 0, r.stderr
    assert "could not delete remote branch feat/w" in r.stderr and "continuing" in r.stderr
    assert git("ls-remote", "origin", "refs/heads/feat/w", cwd=root)


def fake_docker(tmp_path, source, rc=0):
    """A docker with one running container, `stack-1`, that mounts `source`."""
    docker = tmp_path / "docker"
    docker.write_text(f"#!/bin/sh\n[ {rc} = 0 ] || exit {rc}\n[ \"$1\" = ps ] && echo abc && exit\nprintf '/stack-1\\t/var/lib/x\\t{source}\\n'\n")
    docker.chmod(0o755)
    return {"PR_FLOW_DOCKER": str(docker)}


@pytest.mark.parametrize("prefix", ["", "/host_mnt"])
def test_teardown_keeps_a_worktree_a_running_container_mounts(repo, tmp_path, prefix):
    root, _ = repo
    assert run("start", "w", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-w"
    r = run("teardown", "feat/w", cwd=root, env=fake_docker(tmp_path, f"{prefix}{wt.resolve()}/src"))
    assert r.returncode == 2 and "stack-1 mounts" in r.stderr and "pr-flow teardown" in r.stderr
    assert wt.is_dir() and git("branch", "--list", "feat/w", cwd=root)


@pytest.mark.parametrize("suffix, rc", [("-other", 0), ("", 1)])
def test_teardown_goes_on_when_no_container_mounts_the_worktree_or_docker_fails(repo, tmp_path, suffix, rc):
    root, _ = repo
    assert run("start", "w", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-w"
    r = run("teardown", "feat/w", cwd=root, env=fake_docker(tmp_path, f"{wt.resolve()}{suffix}", rc))
    assert r.returncode == 0 and not wt.exists(), r.stderr


def test_teardown_from_a_worktree_that_is_already_gone(repo):
    root, wt = merged_branch(repo)
    assert run("teardown", "feat/w", cwd=root).returncode == 0
    r = run("-C", str(wt), "teardown", cwd=root)
    assert r.returncode == 0 and "already gone" in r.stderr, r.stderr
    assert run("-C", str(wt), "watch", cwd=root).returncode == 2


@pytest.mark.parametrize("merged", [True, False])
def test_teardown_from_a_removed_worktree_still_checks_the_branch_it_left(repo, merged):
    root, wt = merged_branch(repo)
    if not merged:
        git("commit", "-q", "--allow-empty", "-m", "unmerged", cwd=wt)
    git("worktree", "remove", "--force", str(wt), cwd=root)
    r = run("-C", str(wt), "teardown", cwd=root)
    assert r.returncode == (0 if merged else 2), r.stderr
    assert bool(git("branch", "--list", "feat/w", cwd=root)) != merged


def test_teardown_reads_the_mounts_docker_still_prints_when_another_container_just_ended(repo, tmp_path):
    root, _ = repo
    assert run("start", "w", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-w"
    env = fake_docker(tmp_path, wt.resolve())
    with (tmp_path / "docker").open("a") as f:
        f.write("echo 'no such object: def' >&2\nexit 1\n")
    r = run("teardown", "feat/w", cwd=root, env=env)
    assert r.returncode == 2 and "stack-1 mounts" in r.stderr and wt.is_dir()


def discard(root, *args, **replay):
    return run("teardown", *args, "--discard", cwd=root, replay=replay)


def test_teardown_discard_needs_the_branch_by_name(repo):
    root, _ = repo
    assert run("start", "w", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-w"
    r = run("teardown", "--discard", cwd=wt)
    assert r.returncode == 2 and "name the branch" in r.stderr and wt.is_dir()


@pytest.mark.parametrize("authors, gone", [(["me"], True), (["them"], False), ([], False)])
def test_teardown_discard_keeps_a_backup_and_deletes_only_the_users_branch_on_origin(repo, authors, gone):
    root, origin = repo
    wt, head = pushed_pr_branch(repo, "w", ["work"])
    (wt / "work").write_text("changed\n")
    (wt / "new file").write_text("untracked\n")
    assert run("teardown", "w", cwd=root).returncode == 2 and wt.is_dir()
    r = discard(root, "w", pr_authors=authors)
    assert r.returncode == 0, r.stderr
    assert not wt.exists() and not git("branch", "--list", "feat/w", cwd=root)
    assert (git("branch", "--list", "feat/w", cwd=origin) == "") == gone
    ref = r.stdout.split("git branch feat/w ")[1].split(")")[0]
    assert git("rev-parse", f"{ref}^", cwd=root) == head
    assert git("show", f"{ref}:work", cwd=root) == "changed" and git("show", f"{ref}:new file", cwd=root) == "untracked"


def test_teardown_discard_drops_backups_older_than_a_month(repo):
    root, _ = repo
    pushed_pr_branch(repo, "w", ["work"])
    for stamp in "20200101-000000", "29990101-000000":
        git("update-ref", f"refs/pr-flow-backup/{stamp}/local/feat/x", "HEAD", cwd=root)
    assert discard(root, "w").returncode == 0
    kept = git("for-each-ref", "--format=%(refname)", "refs/pr-flow-backup", cwd=root)
    assert "20200101" not in kept and "29990101" in kept and "local/feat/w" in kept


def test_teardown_discard_stops_when_origin_cannot_be_read(repo, tmp_path):
    root, origin = repo
    wt, _ = pushed_pr_branch(repo, "w", ["work"])
    r = run("teardown", "w", "--discard", cwd=root, env=flaky_git(tmp_path), replay={"pr_authors": ["me"]})
    assert r.returncode == 2 and "could not read origin" in r.stderr
    assert wt.exists() and git("branch", "--list", "feat/w", cwd=origin)


def test_teardown_discard_never_deletes_a_commit_pushed_after_the_backup(repo, tmp_path):
    root, origin = repo
    pushed_pr_branch(repo, "w", ["work"])
    path = tmp_path / "git-race"   # somebody pushes just before the delete goes out
    path.write_text(f'#!/bin/sh\ncase "$*" in *--delete*) git --git-dir={origin} update-ref refs/heads/feat/w '
                    f'"$(git --git-dir={origin} -c user.name=t -c user.email=t@e commit-tree -p feat/w -m theirs feat/w^{{tree}})";; esac\nexec git "$@"\n')
    path.chmod(0o755)
    r = run("teardown", "w", "--discard", cwd=root, env={"PR_FLOW_GIT": str(path)}, replay={"pr_authors": ["me"]})
    assert "could not delete remote branch" in r.stderr, r.stderr
    assert git("log", "-1", "--format=%s", "feat/w", cwd=origin) == "theirs"


@pytest.mark.parametrize("work", ["none", "commit", "edit", "stash"])
def test_teardown_discard_refuses_work_in_a_repository_inside_the_worktree(repo, tmp_path, work):
    root, _ = repo
    lib = tmp_path / "lib"
    subprocess.run(["git", "init", "-q", str(lib)], check=True)
    ids = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "protocol.file.allow=always")
    git(*ids, "commit", "-q", "--allow-empty", "-m", "lib", cwd=lib)
    wt, _ = pushed_pr_branch(repo, "w", ["work"])
    git(*ids, "submodule", "add", "-q", str(lib), "lib", cwd=wt)
    if work == "commit":
        git(*ids, "commit", "-q", "--allow-empty", "-m", "only here", cwd=wt / "lib")
    elif work == "edit":
        (wt / "lib" / "f").write_text("x\n")
    elif work == "stash":
        git(*ids, "submodule", "--quiet", "foreach", "echo x > f && git add f && git -c user.name=t -c user.email=t@e stash -q", cwd=wt)
    devc, log = fake_devc(tmp_path)
    r = run("teardown", "w", "--discard", cwd=root, env={"PR_FLOW_DEVC": str(devc)}, replay={})
    assert log.exists() == (work == "none")   # a refusal comes before the dev container is taken down
    assert (r.returncode, wt.exists()) == ((0, False) if work == "none" else (2, True)), r.stderr
    assert work == "none" or "repository of its own" in r.stderr


def test_teardown_discard_refuses_a_branch_in_the_middle_of_a_rebase(repo):
    root, _ = repo
    wt, _ = pushed_pr_branch(repo, "w", ["work"])
    subprocess.run(["git", "-c", "sequence.editor=sed -i.bak s/^pick/edit/", "rebase", "-q", "-i", "HEAD~1"], cwd=wt,
                   capture_output=True, check=True)
    r = discard(root, "w")
    assert r.returncode == 2 and "middle of a rebase" in r.stderr and "kept for" not in r.stdout and wt.exists()


def changed_elsewhere(repo, tmp_path, steps):
    """A PR of two commits whose branch then goes through `steps` in another clone, as with GitHub's Update branch or a
    session elsewhere: this one has neither the base's new commits nor the PR's. Return (worktree, the PR's first head, its head now)."""
    root, origin = repo
    away = tmp_path / "away"

    def put(where, line, text, *how):
        """Commit the file `shared`, of 20 lines, with one of them changed."""
        f = where / "shared"
        lines = f.read_text().splitlines() if f.exists() else [str(n) for n in range(20)]
        f.write_text("\n".join([*lines[:line], text, *lines[line + 1:]]) + "\n")
        git("add", "shared", cwd=where)
        git("commit", "-q", *(how or ("-m", text)), cwd=where)
    put(root, 0, "first")
    git("push", "-q", "origin", "main", cwd=root)
    wt, _ = pushed_pr_branch(repo, "w", ["w.py"])
    put(wt, 3, "of the PR")
    git("push", "-q", "origin", "HEAD", cwd=wt)
    git("clone", "-q", "-c", "user.email=t@example.com", "-c", "user.name=t", str(origin), str(away), cwd=tmp_path)
    for n, step in enumerate(steps):
        if step in ("merge", "rebase", "merge by hand", "conflict"):   # each after a commit on the base, far from the PR's line or on it
            git("checkout", "-q", "main", cwd=away)
            put(away, 3 if step == "conflict" else 15, f"of the base {n}")
            git("push", "-q", "origin", "main", cwd=away)
        if step == "another branch":
            git("checkout", "-q", "-b", "other", "origin/main", cwd=away)
            put(away, 9, "of the other")
        git("checkout", "-q", "feat/w", cwd=away)
        if how := {"merge": ["merge", "main"], "merge by hand": ["merge", "main"], "conflict": ["merge", "-X", "ours", "main"],
                   "another branch": ["merge", "other"], "rebase": ["rebase", "main"], "drop": ["reset", "--hard", "HEAD~1"]}.get(step):
            git(how[0], "-q", *how[1:], cwd=away)
        if step in ("merge by hand", "amend"):
            put(away, 3, "of somebody", "--amend", "--no-edit")
        if step == "commit":
            put(away, 9, "one more")
    git("push", "-q", "--force", "origin", "feat/w", cwd=away)
    return wt, git("rev-parse", "HEAD", cwd=wt), git("rev-parse", "HEAD", cwd=away)


@pytest.mark.parametrize("steps, rc", [
    (["merge"], 0), (["merge", "merge"], 0), (["rebase"], 0), (["merge", "rebase"], 0),
    (["merge", "commit"], 2), (["merge by hand"], 2), (["rebase", "amend"], 2), (["conflict"], 2),
    (["rebase", "drop"], 2), (["another branch"], 2)])
def test_a_yes_for_a_commit_holds_only_while_the_base_is_all_that_came_in(repo, tmp_path, steps, rc):
    wt, agreed, head = changed_elsewhere(repo, tmp_path, steps)
    r = run("watch", "--merge", "--head", agreed[:9], cwd=wt, replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)]})
    assert r.returncode == rc and bool(merge_calls(wt)) == (rc == 0), r.stderr + r.stdout
    if rc:
        assert "not just the approved" in r.stderr and "not merged" in r.stderr
    else:
        assert f"{head[:12]} makes the same change as the approved {agreed[:9]}" in r.stdout


def test_a_yes_for_a_commit_that_is_not_here_needs_its_whole_id(repo, tmp_path):
    # Rebased elsewhere, watched from a clone made since: only origin still has the commit, on no branch.
    _, agreed, head = changed_elsewhere(repo, tmp_path, ["rebase"])
    late = tmp_path / "late"
    git("clone", "-q", "--no-local", str(repo[1]), str(late), cwd=tmp_path)   # a local clone copies every commit there is
    replay = {"pr_view": [dict(pr(checks=[check("SUCCESS")], head=head), headRefName="feat/w")]}
    r = run("watch", "7", "--merge", "--head", agreed[:9], cwd=late, replay=replay)
    assert r.returncode == 2 and "whole id" in r.stderr and "not merged" in r.stderr and merge_calls(late) == [], r.stderr
    r = run("watch", "7", "--merge", "--head", agreed, cwd=late, replay=replay)
    assert last(r).startswith("pr-flow: watch merged"), r.stderr + r.stdout


def off_its_lower_pr(repo, left):
    """PR 7 was approved on feat/a, where it showed b.py alone. Then feat/a went, as `left` says, and main has no a.py, which PR
    7's branch still holds. Return (its worktree, its view on main, what GitHub knows of feat/a)."""
    root, _ = repo
    wt, view = stacked_pr(repo)
    lower = root / ".claude" / "worktrees" / "feat-a"
    held = [git("rev-parse", "HEAD", cwd=lower)]
    if left in ("renamed a.py", "amended"):
        git("mv", "a.py", "c.py", cwd=lower)
        git("commit", "-q", *(["--amend", "--no-edit"] if left == "amended" else ["-m", "c"]), cwd=lower)
        held.insert(0, git("rev-parse", "HEAD", cwd=lower))
    if left != "closed":
        git("merge", "-q", "--squash", "feat/a", cwd=root)
        git("commit", "-q", "-m", "a, squashed", cwd=root)
    if left == "reverted":
        git("revert", "--no-edit", "HEAD", cwd=root)
    git("commit", "-q", "--allow-empty", "-m", "news", cwd=root)
    git("push", "-q", "origin", "main", ":feat/a", cwd=root)
    return wt, dict(view, baseRefName="main"), {"feat/a": held}


def onto_main(wt, how):
    """Bring main into the branch of `wt`, with a merge or by a rebase of its own last commit, and push; return its new head."""
    git("fetch", "-q", "origin", "main", cwd=wt)
    git(*{"merge": ["merge", "--no-edit", "origin/main"], "rebase": ["rebase", "--onto", "origin/main", "HEAD~1"]}[how], cwd=wt)
    git("push", "-q", "--force", "origin", "HEAD", cwd=wt)
    return git("rev-parse", "HEAD", cwd=wt)


@pytest.mark.parametrize("how, rc", [("merge", 2), ("rebase", 0)])   # a merge keeps a.py, so PR 7 now adds it to main
@pytest.mark.parametrize("left", ["renamed a.py", "amended", "closed", "reverted"])
def test_a_yes_for_a_stacked_pr_does_not_cover_what_the_pr_below_it_held(repo, left, how, rc):
    wt, view, held = off_its_lower_pr(repo, left)
    r = run("watch", "--merge", "--head", view["headRefOid"], cwd=wt,
            replay={"pr_view": [dict(view, headRefOid=onto_main(wt, how))], "targeted": held})
    assert r.returncode == rc and bool(merge_calls(wt)) == (rc == 0), r.stderr + r.stdout


def test_a_yes_does_not_cover_what_a_force_push_took_off_the_base(repo):
    wt, view = stacked_pr(repo)
    held = git("rev-parse", "origin/feat/a", cwd=wt)
    new = git("commit-tree", "origin/main^{tree}", "-p", "origin/main", "-m", "without a.py", cwd=wt)
    git("push", "-q", "--force", "origin", f"{new}:refs/heads/feat/a", cwd=wt)
    git("merge", "-q", "--no-edit", new, cwd=wt)
    git("push", "-q", "origin", "HEAD", cwd=wt)
    r = run("watch", "--merge", "--into", "feat/a", "--head", view["headRefOid"], cwd=wt,
            replay={"pr_view": [dict(view, headRefOid=git("rev-parse", "HEAD", cwd=wt))], "targeted": {"feat/a": [new, held]}})
    assert r.returncode == 2 and "not just the approved" in r.stderr and merge_calls(wt) == [], r.stderr + r.stdout


@pytest.mark.parametrize("known_by", ["targeted", "merged_heads"])   # the second for a PR that was on main from the start
def test_a_yes_holds_after_a_rebase_off_a_squash_merged_pr_whose_file_it_edits(repo, known_by):
    root, _ = repo
    lower, a = pushed_pr_branch(repo, "a", ["a.py"])
    assert run("start", "b", "--base", "feat/a", cwd=root).returncode == 0
    wt = lower.parent / "feat-b"
    (wt / "a.py").write_text("x\nof b\n")
    git("commit", "-q", "-a", "-m", "b", cwd=wt)
    approved = git("rev-parse", "HEAD", cwd=wt)
    git("merge", "-q", "--squash", "feat/a", cwd=root)
    git("commit", "-q", "-m", "a, squashed", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    view = dict(pr(checks=[check("SUCCESS")], head=onto_main(wt, "rebase")), baseRefName="main")
    r = run("watch", "--merge", "--head", approved, cwd=wt,
            replay={"pr_view": [view], known_by: {"targeted": {"feat/a": [a]}, "merged_heads": [a]}[known_by]})
    assert last(r).startswith("pr-flow: watch merged") and "left out" not in r.stdout, r.stderr + r.stdout


def test_a_clone_of_a_part_of_the_repo_fetches_no_merged_pr_it_lacks(repo):
    """Such a clone asks its origin for each commit it is asked about and lacks: a hundred merged PRs, a hundred fetches."""
    wt, view = stacked_pr(repo)
    git("config", "remote.origin.promisor", "true", cwd=wt)
    git("config", "remote.origin.partialclonefilter", "blob:none", cwd=wt)
    trace = wt.parent / "trace"
    r = run("watch", "--merge", "--head", view["headRefOid"], cwd=wt, env={"GIT_TRACE": str(trace)},
            replay={"pr_view": [dict(view, baseRefName="main", headRefOid=onto_main(wt, "rebase"))],
                    "targeted": {"feat/a": []}, "merged_heads": ["a7" * 20, "b8" * 20]})
    assert last(r).startswith("pr-flow: watch merged"), r.stderr + r.stdout
    assert "fetch origin --no-tags" not in trace.read_text()   # how git fetches what it finds missing


@pytest.mark.parametrize("branch, rc", [("feat/a", 0), ("feat/gone", 2)])
def test_a_yes_for_a_pr_on_a_branch_that_had_no_pr_needs_that_branch(repo, branch, rc):
    wt, view = stacked_pr(repo)
    r = run("watch", "--merge", "--head", view["headRefOid"], cwd=wt,
            replay={"pr_view": [dict(view, baseRefName="main", headRefOid=onto_main(wt, "rebase"))], "targeted": {branch: []}})
    assert r.returncode == rc and bool(merge_calls(wt)) == (rc == 0) == ("needs a new go" not in r.stderr), r.stderr + r.stdout


@pytest.mark.parametrize("approved, rc", [("head", 0), ("0123456789", 2)])
def test_watch_merge_merges_only_the_named_commit(repo, approved, rc):
    wt, head = pushed_pr_branch(repo, "w", ["work"])
    named = head[:9] if approved == "head" else approved
    r = run("watch", "--merge", "--head", named, cwd=wt,
            replay={"pr_view": [pr(checks=[check("SUCCESS")], head=head)], "merged_branches": ["feat/w"]})
    assert r.returncode == rc, r.stderr + r.stdout
    assert bool(merge_calls(wt)) == (rc == 0) and ("not merged" in r.stderr) == (rc == 2)
