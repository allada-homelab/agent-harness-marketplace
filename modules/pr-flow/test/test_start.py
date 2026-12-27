import os
import subprocess

import pytest
from pr_flow_testlib import from_the_other_side, git, popen, run


def test_start_creates_branch_worktree_and_symlink(repo):
    root, _ = repo
    r = run("start", "widget", cwd=root)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-widget"
    assert wt.is_dir()
    assert r.stdout.strip().splitlines()[-1] == f"pr-flow: start ok {wt}"
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=wt) == "feat/widget"
    link = root / ".agents" / "worktrees"
    assert link.is_symlink() and os.readlink(link) == "../.claude/worktrees"
    assert git("rev-parse", "--abbrev-ref", "HEAD", cwd=root) == "main"


def test_start_keeps_explicit_prefix(repo):
    root, _ = repo
    r = run("start", "fix/typo", cwd=root)
    assert r.returncode == 0, r.stderr
    assert (root / ".claude" / "worktrees" / "fix-typo").is_dir()


def test_parallel_starts_all_succeed_with_commit_graph_writes_on(repo):
    # fetch.writeCommitGraph takes commit-graph-chain.lock, which git never retries: parallel
    # starts (a workflow's isolated agents) each failed on another's lock.
    root, _ = repo
    git("config", "fetch.writeCommitGraph", "true", cwd=root)
    procs = [popen("start", f"par-{i}", cwd=root) for i in range(8)]
    failed = [p.communicate()[1] for p in procs if p.wait() != 0]
    assert failed == []


def test_start_is_idempotent(repo):
    root, _ = repo
    assert run("start", "widget", cwd=root).returncode == 0
    r = run("start", "widget", cwd=root)
    assert r.returncode == 0, r.stderr
    assert "already" in r.stderr


def test_start_carries_uncommitted_edits_by_tagged_stash(repo):
    root, _ = repo
    (root / "README.md").write_text("edited\n")
    (root / "new.txt").write_text("new\n")
    r = run("start", "carry", "--carry", cwd=root)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-carry"
    assert (wt / "README.md").read_text() == "edited\n"
    assert (wt / "new.txt").read_text() == "new\n"
    assert git("status", "--porcelain", cwd=root) == ""
    assert git("stash", "list", cwd=root) == ""
    assert "carried: 2 path(s)" in r.stderr


def test_start_refuses_dirty_main_without_carry(repo):
    root, _ = repo
    (root / "README.md").write_text("edited\n")
    (root / "new.txt").write_text("new\n")
    r = run("start", "widget", cwd=root)
    assert r.returncode == 2
    assert "--carry" in r.stderr and "--leave-dirty" in r.stderr
    assert not (root / ".claude" / "worktrees" / "feat-widget").exists()
    assert (root / "README.md").read_text() == "edited\n"
    assert (root / "new.txt").read_text() == "new\n"
    assert git("stash", "list", cwd=root) == ""


def test_start_leaves_untracked_files_on_main_without_a_flag(repo):
    root, _ = repo
    (root / "notes.txt").write_text("mine\n")
    r = run("start", "widget", cwd=root)
    assert r.returncode == 0 and "left on main" in r.stderr and "notes.txt" in r.stderr
    assert (root / "notes.txt").exists() and not (root / ".claude" / "worktrees" / "feat-widget" / "notes.txt").exists()


@pytest.mark.parametrize("slug, branch", [("fix-login", "fix/login"), ("docs-x-y", "docs/x-y"), ("feat-a", "feat/a"),
                                          ("fixture-a", "feat/fixture-a"), ("fix", "feat/fix")])
def test_start_and_teardown_read_a_known_prefix_in_the_slug(repo, slug, branch):
    root, _ = repo
    r = run("start", slug, cwd=root)
    assert r.returncode == 0 and git("branch", "--list", branch, cwd=root)
    assert run("teardown", slug, cwd=root).returncode == 0 and not git("branch", "--list", branch, cwd=root)


@pytest.mark.parametrize("work", ["commit", "edit"])
def test_start_refuses_a_slug_whose_worktree_holds_work(repo, work):
    root, _ = repo
    assert run("start", "widget", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-widget"
    (wt / "a.txt").write_text("a\n")
    if work == "commit":
        git("add", "a.txt", cwd=wt)
        git("commit", "-q", "-m", "a", cwd=wt)
    r = run("start", "widget", cwd=root, replay={"pr_url": "https://github.com/o/r/pull/3"})
    assert r.returncode == 2 and str(wt) in r.stderr and "pull/3" in r.stderr and "pick another slug" in r.stderr


def test_start_brings_an_untouched_worktree_up_to_the_base(repo):
    root, _ = repo
    assert run("start", "widget", cwd=root).returncode == 0
    git("commit", "-q", "--allow-empty", "-m", "later", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    r = run("start", "widget", cwd=root)
    assert r.returncode == 0 and "moved it 1 commit(s)" in r.stderr
    assert git("rev-parse", "HEAD", cwd=root / ".claude" / "worktrees" / "feat-widget") == git("rev-parse", "main", cwd=root)


def test_start_leave_dirty_leaves_main_untouched(repo):
    root, _ = repo
    (root / "README.md").write_text("edited\n")
    (root / "new.txt").write_text("new\n")
    r = run("start", "widget", "--leave-dirty", cwd=root)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-widget"
    assert (wt / "README.md").read_text() == "hello\n"
    assert not (wt / "new.txt").exists()
    assert (root / "README.md").read_text() == "edited\n"
    assert (root / "new.txt").read_text() == "new\n"
    assert git("stash", "list", cwd=root) == ""
    assert git("config", "branch.feat/widget.pr-flow-base", cwd=root) == "main"
    assert "left on main" in r.stderr and "new.txt" in r.stderr


def test_start_leave_dirty_conflicts_with_carry(repo):
    root, _ = repo
    (root / "README.md").write_text("edited\n")
    r = run("start", "widget", "--leave-dirty", "--carry", cwd=root)
    assert r.returncode == 2
    assert "mutually exclusive" in r.stderr
    assert not (root / ".claude" / "worktrees" / "feat-widget").exists()
    assert (root / "README.md").read_text() == "edited\n"


def test_start_base_outside_single_branch_refspec(repo):
    root, _ = repo
    git("push", "-q", "origin", "main:release", cwd=root)
    git("config", "--replace-all", "remote.origin.fetch", "+refs/heads/main:refs/remotes/origin/main", cwd=root)
    git("update-ref", "-d", "refs/remotes/origin/release", cwd=root)
    r = run("start", "widget", "--base", "release", cwd=root)
    assert r.returncode == 0, r.stderr
    assert git("config", "branch.feat/widget.pr-flow-base", cwd=root) == "release"


def test_start_carry_specific_path(repo):
    root, _ = repo
    (root / "README.md").write_text("edited\n")
    (root / "new.txt").write_text("new\n")
    r = run("start", "carry2", "--carry", "README.md", cwd=root)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-carry2"
    assert (wt / "README.md").read_text() == "edited\n"
    assert not (wt / "new.txt").exists()
    assert (root / "README.md").read_text() == "hello\n"
    assert (root / "new.txt").read_text() == "new\n"
    assert git("stash", "list", cwd=root) == ""


def test_start_carry_nonexistent_path_fails(repo):
    root, _ = repo
    (root / "README.md").write_text("edited\n")
    r = run("start", "carry3", "--carry", "nope.txt", cwd=root)
    assert r.returncode == 2
    assert not (root / ".claude" / "worktrees" / "feat-carry3").exists()
    assert git("stash", "list", cwd=root) == ""


def test_start_carry_refuses_worktreeinclude_target(repo):
    root, _ = repo
    (root / ".env").write_text("X=1\n")
    (root / ".worktreeinclude").write_text(".env\n")
    git("add", ".worktreeinclude", cwd=root)
    git("commit", "-q", "-m", "wti", cwd=root)
    git("push", "-q", cwd=root)
    (root / "README.md").write_text("edited\n")
    r = run("start", "y", "--carry", ".env", cwd=root)
    assert r.returncode == 2
    assert "worktreeinclude" in r.stderr
    assert not (root / ".claude" / "worktrees" / "feat-y").exists()
    assert git("stash", "list", cwd=root) == ""
    assert (root / ".env").read_text() == "X=1\n"
    assert (root / "README.md").read_text() == "edited\n"


def test_start_carry_ignored_when_main_is_clean(repo):
    root, _ = repo
    r = run("start", "clean", "--carry", cwd=root)
    assert r.returncode == 0, r.stderr
    assert "--carry ignored: nothing to carry" in r.stderr
    assert (root / ".claude" / "worktrees" / "feat-clean").is_dir()


def test_start_carry_ignored_from_worktree(repo):
    root, _ = repo
    assert run("start", "first", cwd=root).returncode == 0
    wt1 = root / ".claude" / "worktrees" / "feat-first"
    r = run("start", "second", "--carry", cwd=wt1)
    assert r.returncode == 0, r.stderr
    assert "--carry ignored: run start from the main checkout" in r.stderr
    assert (root / ".claude" / "worktrees" / "feat-second").is_dir()


def test_start_refuses_real_agents_worktrees_dir(repo):
    root, _ = repo
    (root / ".agents" / "worktrees").mkdir(parents=True)
    r = run("start", "widget", cwd=root)
    assert r.returncode == 2
    assert ".agents/worktrees" in r.stderr


def test_start_honors_worktreeinclude(repo):
    root, _ = repo
    (root / ".env").write_text("X=1\n")
    (root / ".worktreeinclude").write_text(".env\n")
    git("add", ".worktreeinclude", cwd=root)
    git("commit", "-q", "-m", "wti", cwd=root)
    git("push", "-q", cwd=root)
    r = run("start", "inc", cwd=root)
    assert r.returncode == 0, r.stderr
    assert (root / ".claude" / "worktrees" / "feat-inc" / ".env").read_text() == "X=1\n"
    # .env is untracked (never committed), so it also makes root dirty and triggers the
    # carry-over stash — it must be COPIED to the worktree, not moved out of root by it.
    assert (root / ".env").read_text() == "X=1\n"
    assert git("stash", "list", cwd=root) == ""
    # The exclude pathspec left nothing to actually stash here (.env was the only dirty
    # content); that must not be mistaken for a failed stash apply.
    assert "conflicted" not in r.stderr


def test_start_worktreeinclude_rejects_parent_traversal(repo):
    root, _ = repo
    (root.parent / "outside.txt").write_text("secret\n")
    (root / ".worktreeinclude").write_text("../outside.txt\n")
    git("add", ".worktreeinclude", cwd=root)
    git("commit", "-q", "-m", "wti-traversal", cwd=root)
    git("push", "-q", cwd=root)
    r = run("start", "esc", cwd=root)
    assert r.returncode == 2
    assert "outside.txt" in r.stderr
    assert not (root / ".claude" / "worktrees" / "feat-esc").exists()


def test_start_worktreeinclude_rejects_absolute_pattern(repo):
    root, _ = repo
    (root / ".worktreeinclude").write_text("/etc/hostname\n")
    git("add", ".worktreeinclude", cwd=root)
    git("commit", "-q", "-m", "wti-abs", cwd=root)
    git("push", "-q", cwd=root)
    r = run("start", "abs", cwd=root)
    assert r.returncode == 2
    assert "/etc/hostname" in r.stderr
    assert not (root / ".claude" / "worktrees" / "feat-abs").exists()


def test_start_preserves_exclude_file_missing_trailing_newline(repo):
    root, _ = repo
    (root / ".git" / "info").mkdir(parents=True, exist_ok=True)
    (root / ".git" / "info" / "exclude").write_text("node_modules")
    assert run("start", "one", cwd=root).returncode == 0
    r = run("start", "two", cwd=root)
    assert r.returncode == 0, r.stderr
    lines = (root / ".git" / "info" / "exclude").read_text().splitlines()
    assert lines.count("node_modules") == 1
    assert lines.count("/.claude/worktrees/") == 1
    assert lines.count("/.agents/worktrees") == 1


def test_start_carry_restores_work_when_branch_already_exists(repo):
    # Finding 1: the carry stash must never be orphaned. A pre-existing local branch makes
    # `worktree add -b` fail; the uncommitted work has to land back in the main checkout.
    root, _ = repo
    git("branch", "feat/dup", cwd=root)
    (root / "README.md").write_text("edited\n")
    r = run("start", "dup", "--carry", cwd=root)
    assert r.returncode == 2
    assert "already exists" in r.stderr
    assert (root / "README.md").read_text() == "edited\n"
    assert git("status", "--porcelain", cwd=root).splitlines() == ["M README.md"]  # helper strips the leading space
    assert git("stash", "list", cwd=root) == ""
    assert not (root / ".claude" / "worktrees" / "feat-dup").exists()


@pytest.mark.parametrize("pattern", [".venv", ".venv/bin/python", ".direnv"])
def test_start_worktreeinclude_refuses_a_virtualenv(repo, pattern):
    root, _ = repo
    venv = root / ".direnv" / "python-3.12" if pattern == ".direnv" else root / ".venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "pyvenv.cfg").write_text("home = /usr/bin\n")
    (venv / "bin" / "python").write_text("")
    (root / ".worktreeinclude").write_text(pattern + "\n")
    (root / ".git" / "info" / "exclude").open("a").write(".venv\n.direnv\n")
    git("add", ".worktreeinclude", cwd=root)
    git("commit", "-q", "-m", "wti-venv", cwd=root)
    git("push", "-q", cwd=root)
    r = run("start", "venv", cwd=root)
    assert r.returncode == 2 and "virtualenv" in r.stderr
    assert not (root / ".claude" / "worktrees" / "feat-venv").exists()


def test_start_refuses_protected_slug_before_prefixing(repo):
    root, _ = repo
    r = run("start", "main", cwd=root)
    assert r.returncode == 2
    assert "protected" in r.stderr
    assert not (root / ".claude" / "worktrees" / "feat-main").exists()


def test_start_carry_resolves_path_relative_to_cwd_subdir(repo):
    root, _ = repo
    sub = root / "pkg"
    sub.mkdir()
    (sub / "mod.py").write_text("x = 1\n")
    (root / "other.txt").write_text("other\n")
    r = run("start", "subcarry", "--carry", "mod.py", cwd=sub)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-subcarry"
    assert (wt / "pkg" / "mod.py").read_text() == "x = 1\n"
    assert not (wt / "other.txt").exists()
    assert not (sub / "mod.py").exists()
    assert (root / "other.txt").read_text() == "other\n"


def test_start_carries_everything_beside_a_gitignored_worktreeinclude_target(repo):
    root, _ = repo
    (root / ".gitignore").write_text(".env\nsecrets/\n")
    (root / ".worktreeinclude").write_text(".env\nsecrets\n")
    git("add", ".", cwd=root)
    git("commit", "-q", "-m", "ignore", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    (root / ".env").write_text("A=1\n")
    (root / "secrets").mkdir()
    (root / "secrets" / "key").write_text("k\n")
    (root / "README.md").write_text("edited\n")
    (root / "new.txt").write_text("new\n")
    r = run("start", "x", "--carry", cwd=root)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-x"
    assert [(wt / f).read_text() for f in ("README.md", "new.txt", ".env", "secrets/key")] == ["edited\n", "new\n", "A=1\n", "k\n"]
    assert git("status", "--porcelain", cwd=root) == git("stash", "list", cwd=root) == "" and (root / ".env").exists()


def test_start_carry_refuses_file_inside_worktreeinclude_dir(repo):
    root, _ = repo
    (root / "secrets").mkdir()
    (root / "secrets" / "api.key").write_text("k\n")
    (root / ".worktreeinclude").write_text("secrets\n")
    git("add", ".worktreeinclude", cwd=root)
    git("commit", "-q", "-m", "wti-dir", cwd=root)
    git("push", "-q", cwd=root)
    (root / "README.md").write_text("edited\n")
    r = run("start", "sec", "--carry", "secrets/api.key", cwd=root)
    assert r.returncode == 2
    assert "worktreeinclude" in r.stderr
    assert (root / "secrets" / "api.key").read_text() == "k\n"


def test_start_worktreeinclude_allows_claude_settings_but_skips_worktrees(repo):
    root, _ = repo
    (root / ".claude").mkdir(exist_ok=True)
    (root / ".claude" / "settings.local.json").write_text('{"ok": true}\n')
    (root / ".worktreeinclude").write_text(".claude/settings.local.json\n.claude/worktrees/**\n")
    git("add", ".worktreeinclude", cwd=root)
    git("commit", "-q", "-m", "wti-claude", cwd=root)
    git("push", "-q", cwd=root)
    r = run("start", "clset", cwd=root)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-clset"
    assert (wt / ".claude" / "settings.local.json").read_text() == '{"ok": true}\n'
    assert not (wt / ".claude" / "worktrees").exists()


def test_start_worktreeinclude_symlinks_top_level_and_inside_dir(repo):
    root, _ = repo
    (root.parent / "secret.txt").write_text("outside\n")
    (root / "config").mkdir()
    (root / "config" / "dev.env").write_text("A=1\n")
    (root / ".git" / "info" / "exclude").open("a").write("config/\n")
    (root / "local.env").symlink_to("config/dev.env")
    (root / "dirinc").mkdir()
    (root / "dirinc" / "ext-link").symlink_to(root.parent / "secret.txt")
    (root / ".worktreeinclude").write_text("local.env\ndirinc\n")
    git("add", ".worktreeinclude", cwd=root)
    git("commit", "-q", "-m", "wti-sym", cwd=root)
    git("push", "-q", cwd=root)
    r = run("start", "sym", cwd=root)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-sym"
    # Top-level symlink copied to its link's repo-relative path, not the resolved target path.
    assert (wt / "local.env").read_text() == "A=1\n"
    assert not (wt / "config" / "dev.env").exists()
    # Symlink inside matched directory preserved as symlink (symlinks=True), not dereferenced copy.
    assert (wt / "dirinc" / "ext-link").is_symlink()


def test_start_refuses_worktree_path_collision(repo):
    root, _ = repo
    assert run("start", "feat/a-b", cwd=root).returncode == 0
    r = run("start", "feat/a/b", cwd=root)
    assert r.returncode == 2
    assert "already exists for another branch" in r.stderr


def test_start_carry_rolls_back_stash_when_failure_happens_after_stashing(repo, tmp_path):
    # Trigger a real failure AFTER git stash push has succeeded (during `git config`),
    # proving the stashed edits are restored to main and no partial worktree/branch/stash remains.
    root, _ = repo
    (root / "README.md").write_text("edited-after-stash\n")
    (root / "new.txt").write_text("untracked\n")
    fake_git = tmp_path / "fake-git"
    fake_git.write_text(
        "#!/bin/sh\n"
        "if [ \"$1\" = \"config\" ] && echo \"$2\" | grep -q 'pr-flow-base'; then\n"
        "  echo 'simulated config failure' >&2\n"
        "  exit 1\n"
        "fi\n"
        "exec git \"$@\"\n"
    )
    fake_git.chmod(0o755)
    r = run("start", "rollback", "--carry", cwd=root, env={"PR_FLOW_GIT": str(fake_git)})
    assert r.returncode == 2
    assert "simulated config failure" in r.stderr
    assert (root / "README.md").read_text() == "edited-after-stash\n"
    assert (root / "new.txt").read_text() == "untracked\n"
    assert git("stash", "list", cwd=root) == ""
    assert not (root / ".claude" / "worktrees" / "feat-rollback").exists()
    assert "feat/rollback" not in git("branch", "--list", cwd=root)


@pytest.mark.parametrize("pattern", [".claude", ".claude/", ".claude/**"])
def test_start_worktreeinclude_naming_dot_claude_never_copies_worktrees(repo, pattern):
    root, _ = repo
    assert run("start", "first", cwd=root).returncode == 0  # an existing worktree, with its own venv
    venv = root / ".claude" / "worktrees" / "feat-first" / ".venv"
    venv.mkdir()
    (venv / "pyvenv.cfg").write_text("home = /usr\n")
    (root / ".claude" / "settings.local.json").write_text("{}\n")
    (root / ".worktreeinclude").write_text(pattern + "\n")
    git("add", ".worktreeinclude", cwd=root)
    git("commit", "-q", "-m", "inc", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    r = run("start", "second", cwd=root)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-second"
    assert (wt / ".claude" / "settings.local.json").read_text() == "{}\n"
    assert not (wt / ".claude" / "worktrees").exists()


def test_start_carry_takes_a_deleted_root_relative_path_from_a_subdir(repo):
    root, _ = repo
    (root / "docs").mkdir()
    (root / "docs" / "old.md").write_text("old\n")
    (root / "pkg").mkdir()
    (root / "pkg" / "keep.py").write_text("x = 1\n")
    git("add", "docs", "pkg", cwd=root)
    git("commit", "-q", "-m", "files", cwd=root)
    git("push", "-q", "origin", "main", cwd=root)
    (root / "docs" / "old.md").unlink()
    r = run("start", "del", "--carry", "docs/old.md", cwd=root / "pkg")
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-del"
    assert not (wt / "docs" / "old.md").exists()
    assert not git("status", "--porcelain", cwd=root)


def test_start_carry_moves_a_symlink_not_its_target(repo):
    root, _ = repo
    (root / "link").symlink_to("README.md")
    r = run("start", "ln", "--carry", "link", cwd=root)
    assert r.returncode == 0, r.stderr
    wt = root / ".claude" / "worktrees" / "feat-ln"
    assert (wt / "link").is_symlink() and not (root / "link").exists()


def test_start_does_not_count_finder_ds_store_files_as_dirty(repo):
    root, _ = repo
    (root / ".DS_Store").write_bytes(b"\0")
    (root / "photos").mkdir()
    (root / "photos" / ".DS_Store").write_bytes(b"\0")  # an untracked dir holding only Finder junk
    r = run("start", "widget", cwd=root)
    assert r.returncode == 0, r.stderr
    assert "left on main" not in r.stderr


def test_start_carry_leaves_ds_store_files_on_main(repo):
    root, _ = repo
    (root / ".DS_Store").write_bytes(b"\0")
    (root / "README.md").write_text("edited\n")
    assert run("start", "widget", "--carry", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-widget"
    assert (wt / "README.md").read_text() == "edited\n"
    assert (root / ".DS_Store").exists() and not (wt / ".DS_Store").exists()


def conflicted(root, path="README.md"):
    """Leave `path` unmerged in main's index with conflict markers, as a conflicted `pull --autostash` does."""
    blobs = [git("hash-object", "-w", "--stdin", cwd=root, input=f"{side}\n") for side in ("base", "ours", "theirs")]
    git("update-index", "--force-remove", path, cwd=root)
    git("update-index", "--index-info", cwd=root,
        input="".join(f"100644 {b} {stage}\t{path}\n" for stage, b in enumerate(blobs, 1)))
    (root / path).write_text("<<<<<<< ours\nours\n=======\ntheirs\n>>>>>>> theirs\n")


def test_start_carry_moves_conflicted_paths_with_their_markers(repo):
    root, _ = repo
    conflicted(root)
    r = run("start", "cf", "--carry", cwd=root)
    assert r.returncode == 0, r.stderr
    assert "<<<<<<< ours" in (root / ".claude" / "worktrees" / "feat-cf" / "README.md").read_text()
    assert git("status", "--porcelain", cwd=root) == ""


def test_start_carry_path_names_the_command_that_also_carries_a_conflicted_path(repo):
    root, _ = repo
    conflicted(root)
    (root / "new.txt").write_text("new\n")
    r = run("start", "cf", "--carry", "new.txt", cwd=root)
    assert r.returncode == 2
    assert "pr-flow start cf --carry new.txt README.md" in r.stderr


def test_start_pr_adopts_an_open_prs_branch_at_its_head(repo):
    root, _ = repo
    git("switch", "-q", "-c", "fix/x", cwd=root)
    (root / "x.txt").write_text("x\n")
    git("add", "x.txt", cwd=root)
    git("commit", "-q", "-m", "x", cwd=root)
    git("push", "-q", "origin", "fix/x", cwd=root)
    head = git("rev-parse", "HEAD", cwd=root)
    git("switch", "-q", "main", cwd=root)
    git("branch", "-q", "-D", "fix/x", cwd=root)
    info = {"headRefName": "fix/x", "baseRefName": "main", "state": "OPEN", "isCrossRepository": False}
    r = run("start", "--pr", "5", cwd=root, replay={"pr_info": info})
    assert r.returncode == 0, r.stderr
    assert git("rev-parse", "HEAD", cwd=root / ".claude" / "worktrees" / "fix-x") == head


def test_start_pr_refuses_a_fork_pr(repo):
    root, _ = repo
    info = {"headRefName": "x", "baseRefName": "main", "state": "OPEN", "isCrossRepository": True}
    r = run("start", "--pr", "5", cwd=root, replay={"pr_info": info})
    assert r.returncode == 2
    assert "from a fork: True" in r.stderr


def test_start_leaves_a_new_branch_without_an_upstream(repo):
    # Tracking origin/main until `open` pushes would make `git pull` merge main in, and a bare
    # `git push` under push.default=upstream send the branch to main.
    root, _ = repo
    assert run("start", "w", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-w"
    p = subprocess.run(["git", "rev-parse", "--abbrev-ref", "feat/w@{upstream}"], cwd=wt, capture_output=True, text=True)
    assert p.returncode != 0, p.stdout


@pytest.mark.parametrize("state, ok", [("same", True), ("behind", True), ("ahead", True), ("behind with an edit", False), ("diverged", False)])
def test_start_pr_checks_a_worktree_that_is_already_there_against_the_prs_head(repo, tmp_path, state, ok):
    root, origin = repo
    assert run("start", "x", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-x"
    empty = ["commit", "-q", "--allow-empty", "-m", "c"]
    git(*empty, cwd=wt)
    git("push", "-q", "origin", "feat/x", cwd=wt)
    if state not in ("same", "ahead"):   # someone else pushes to the PR
        git("clone", "-q", "-b", "feat/x", str(origin), str(tmp_path / "other"), cwd=root)
        git("-c", "user.name=o", "-c", "user.email=o@example.com", *empty, cwd=tmp_path / "other")
        git("push", "-q", cwd=tmp_path / "other")
    if state in ("ahead", "diverged"):
        git(*empty, cwd=wt)
    if state == "behind with an edit":
        (wt / "README.md").write_text("edited\n")
    before = git("rev-parse", "HEAD", cwd=wt)
    info = {"headRefName": "feat/x", "baseRefName": "main", "state": "OPEN", "isCrossRepository": False}
    r = run("start", "--pr", "5", cwd=root, replay={"pr_info": info})
    assert (r.returncode == 0) == ok, r.stderr
    after, head = git("rev-parse", "HEAD", cwd=wt), git("rev-parse", "feat/x", cwd=origin)
    assert after == (head if state in ("same", "behind") else before)
    if not ok:
        assert "not at the PR's head" in r.stderr


@pytest.mark.parametrize("args, said", [(["--base", "rel"], "based on main and not on rel"), (["--carry"], "into a new one only")])
def test_start_refuses_options_an_existing_worktree_cannot_take(repo, args, said):
    root, _ = repo
    assert run("start", "widget", cwd=root).returncode == 0
    r = run("start", "widget", *args, cwd=root)
    assert r.returncode == 2 and said in r.stderr


def test_start_hands_back_a_worktree_whose_base_merged_and_is_gone(repo):
    root, _ = repo
    git("push", "-q", "origin", "main:refs/heads/par", cwd=root)
    assert run("start", "widget", "--base", "par", cwd=root).returncode == 0
    git("push", "-q", "origin", "--delete", "par", cwd=root)
    r = run("start", "widget", cwd=root)
    assert r.returncode == 0, r.stderr


def test_start_goes_on_when_the_repos_post_checkout_hook_fails(repo):
    # Git has made the worktree by then, and only passes on how the hook ended.
    root, _ = repo
    git("push", "-q", "origin", "main:refs/heads/dev", cwd=root)
    hook = root / ".git" / "hooks" / "post-checkout"
    hook.write_text("#!/bin/sh\necho 'a-tool: not found' >&2\nexit 127\n")
    hook.chmod(0o755)
    (root / ".worktreeinclude").write_text(".env\n")
    (root / ".env").write_text("A=1\n")
    (root / "README.md").write_text("edited\n")
    r = run("start", "x", "--base", "dev", "--carry", cwd=root)
    wt = root / ".claude" / "worktrees" / "feat-x"
    assert r.returncode == 0 and "a-tool: not found" in r.stderr, r.stderr
    assert (wt / "README.md").read_text() == "edited\n" and (wt / ".env").exists()
    assert git("config", "branch.feat/x.pr-flow-base", cwd=root) == "dev" and (root / "README.md").read_text() == "hello\n"


def test_start_names_the_way_out_when_a_worktrees_folder_is_gone(repo):
    root, _ = repo
    assert run("start", "widget", cwd=root).returncode == 0
    subprocess.run(["rm", "-r", str(root / ".claude" / "worktrees" / "feat-widget")], check=True)
    r = run("start", "widget", cwd=root)
    assert r.returncode == 2 and "pr-flow teardown feat/widget" in r.stderr
    assert run("teardown", "feat/widget", cwd=root).returncode == 0
    assert run("start", "widget", cwd=root).returncode == 0


@pytest.mark.parametrize("args", [["widget"], ["--pr", "5"]])
def test_start_says_where_a_worktree_of_the_other_side_of_a_dev_container_is(repo, args):
    root, _ = repo
    assert run("start", "widget", cwd=root).returncode == 0
    wt = root / ".claude" / "worktrees" / "feat-widget"
    here = from_the_other_side(root)
    info = {"headRefName": "feat/widget", "baseRefName": "main", "state": "OPEN", "isCrossRepository": False}
    r = run("start", *args, cwd=here, replay={"pr_info": info})
    assert r.returncode == 2 and f"in {here / wt.relative_to(root)}, but git lists that worktree as {wt}" in r.stderr, r.stderr
    assert "dev container" in r.stderr and "folder is gone" not in r.stderr and "teardown" not in r.stderr
    here.rename(root)
    assert run("start", "widget", cwd=root).returncode == 0
