import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from pr_flow_testlib import git, run

HOOK = Path(__file__).resolve().parents[1] / "hooks" / "protected-branch.py"


def run_hook(event, ev_cwd, tool, tool_input, session="s1", **kw):
    ev = {"session_id": session, "cwd": str(ev_cwd), "hook_event_name": event, "tool_name": tool,
          "tool_input": tool_input}
    if event == "PostToolUse":
        ev["tool_response"] = ""
    return subprocess.run([sys.executable, str(HOOK)], input=json.dumps(ev), text=True, capture_output=True, **kw)


def hint_of(p):
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"] if p.stdout.strip() else None


def fire(tmp_path, file_path, session="s1", tool="Edit"):
    (tmp_path / "tmp").mkdir(exist_ok=True)
    return hint_of(run_hook("PostToolUse", tmp_path, tool, {"file_path": str(file_path)}, session,
                            env=dict(os.environ, TMPDIR=str(tmp_path / "tmp"))))


def test_hints_once_for_tracked_file_on_main(repo, tmp_path):
    root, _ = repo
    hint = fire(tmp_path, root / "README.md")
    assert hint and "pr-flow start" in hint and "--carry" in hint and "main" in hint
    assert fire(tmp_path, root / "README.md") is None            # same session: silent
    assert fire(tmp_path, root / "README.md", session="s2")      # new session: hints again


def test_silent_on_feature_branch(repo, tmp_path):
    root, _ = repo
    git("switch", "-q", "-c", "feat/x", cwd=root)
    assert fire(tmp_path, root / "README.md") is None


def test_silent_for_untracked_file_and_outside_repo(repo, tmp_path):
    root, _ = repo
    (root / ".env").write_text("X=1\n")
    assert fire(tmp_path, root / ".env") is None
    assert fire(tmp_path, tmp_path / "loose.txt") is None


def test_silent_in_linked_worktree_even_on_main_name(repo, tmp_path):
    root, _ = repo
    wt = tmp_path / "wt"
    git("worktree", "add", "-q", "--detach", str(wt), cwd=root)
    git("switch", "-q", "-c", "main-copy", cwd=wt)
    assert fire(tmp_path, wt / "README.md") is None


def test_silent_in_linked_worktree_on_protected_name(repo, tmp_path):
    # A protected NAME ("release") that is not checked out anywhere else — this
    # proves the worktree rule fires independently of whether the branch name
    # happens to be protected, unlike main-copy above which is silent only
    # because "main-copy" isn't in PROTECTED.
    root, _ = repo
    wt = tmp_path / "wt2"
    git("worktree", "add", "-q", "--detach", str(wt), cwd=root)
    git("switch", "-q", "-c", "release", cwd=wt)
    assert fire(tmp_path, wt / "README.md") is None


def test_silent_for_other_tools_and_bad_stdin(repo, tmp_path):
    root, _ = repo
    assert fire(tmp_path, root / "README.md", tool="Bash") is None
    p = subprocess.run([sys.executable, str(HOOK)], input="not json", text=True, capture_output=True)
    assert p.returncode == 0 and p.stdout.strip() == ""


def fire_from(proc_cwd, ev_cwd, file_path, session="s1", tool="Edit"):
    """Like fire(), but the hook process itself runs from proc_cwd while the event's
    own `cwd` field is ev_cwd — proves a relative file_path resolves against ev["cwd"],
    not the hook process's own working directory (pi may send relative paths; Claude
    sends absolute ones, so this only bites non-Claude runners)."""
    (proc_cwd / "tmp").mkdir(exist_ok=True)
    return hint_of(run_hook("PostToolUse", ev_cwd, tool, {"file_path": str(file_path)}, session,
                            cwd=proc_cwd, env=dict(os.environ, TMPDIR=str(proc_cwd / "tmp"))))


def test_relative_file_path_resolves_against_event_cwd(repo, tmp_path):
    root, _ = repo
    # Hook process cwd is tmp_path (not the repo); tool_input.file_path is relative,
    # so it must resolve against ev["cwd"] (= root) to find the tracked file on main.
    hint = fire_from(tmp_path, root, "README.md")
    assert hint and "pr-flow start" in hint

    outside = tmp_path / "elsewhere"
    outside.mkdir()
    assert fire_from(tmp_path, outside, "README.md") is None


def test_marker_lives_in_a_private_per_user_dir(repo, tmp_path):
    root, _ = repo
    assert fire(tmp_path, root / "README.md")
    d = tmp_path / "tmp" / f"pr-flow-hint-{os.getuid()}"
    assert d.is_dir() and (d.stat().st_mode & 0o777) == 0o700
    assert not list((tmp_path / "tmp").glob("pr-flow-hint.*"))


def guard(cwd, command):
    p = run_hook("PreToolUse", cwd, "Bash", {"command": command})
    assert p.stdout == ""
    return p.returncode, p.stderr


@pytest.mark.parametrize("command", [
    "git commit -qm x",
    "git add README.md && git commit -m x",
    "git reset --hard HEAD~1",
    "git switch -c feat/x",
    "git pull",
    "FOO=1 git -c core.pager=cat restore README.md",
])
def test_guard_blocks_mutating_git_on_main(repo, command):
    root, _ = repo
    rc, err = guard(root, command)
    assert rc == 2 and "pr-flow start" in err and "allowMainCheckout" in err


@pytest.mark.parametrize("command", [
    "git status", "git fetch origin", "git pull --ff-only", "git stash list", "git stash show",
    "git merge-base HEAD origin/main", "git log --oneline -1", "echo 'git commit -m x'",
])
def test_guard_allows_read_only_git_on_main(repo, command):
    root, _ = repo
    assert guard(root, command)[0] == 0


def test_guard_follows_cd_and_dash_c_to_the_real_target(repo, tmp_path):
    root, _ = repo
    wt = tmp_path / "wt"
    git("worktree", "add", "-q", "-b", "feat/y", str(wt), cwd=root)
    assert guard(root, f"cd {wt} && git commit -m x")[0] == 0        # a worktree, from main's cwd
    assert guard(root, f"git -C {wt} commit -m x")[0] == 0
    assert guard(tmp_path, f"cd {root} && git commit -m x")[0] == 2  # main, from elsewhere
    assert guard(tmp_path, f"git -C {root} reset --hard")[0] == 2


def test_guard_fails_open_when_target_needs_expansion(repo):
    root, _ = repo
    assert guard(root, "cd $W && git commit -m x")[0] == 0
    assert guard(root, "git -C \"$W\" commit -m x")[0] == 0


def test_guard_silent_off_protected_branch_and_when_opted_out(repo):
    root, _ = repo
    git("switch", "-q", "-c", "feat/z", cwd=root)
    assert guard(root, "git commit -m x")[0] == 0
    git("switch", "-q", "main", cwd=root)
    git("config", "pr-flow.allowMainCheckout", "true", cwd=root)
    assert guard(root, "git commit -m x")[0] == 0


@pytest.mark.parametrize("args", [
    "pr-flow.allowMainCheckout true", "--local --bool pr-flow.allowmaincheckout 1", "set pr-flow.allowMainCheckout yes",
    "--global --add 'pr-flow.allowMainCheckout' true",
])
def test_guard_blocks_an_agent_that_opts_the_repo_out(repo, args):
    root, _ = repo
    rc, err = guard(root, f"git config {args} && git commit -m x")
    assert rc == 2 and "only the user" in err


@pytest.mark.parametrize("args", [
    "pr-flow.allowMainCheckout", "--get pr-flow.allowMainCheckout", "get pr-flow.allowMainCheckout",
    "--unset pr-flow.allowMainCheckout true", "pr-flow.allowMainCheckout false", "pr-flow.allowMainCheckout ''",
    "--bool pr-flow.allowMainCheckout 2>/dev/null || echo unset", "pr-flow.allowMainCheckout > /tmp/x", "user.name true",
])
def test_guard_allows_reading_and_clearing_the_opt_out(repo, args):
    root, _ = repo
    assert guard(root, f"git config {args}")[0] == 0


@pytest.fixture
def local_only(repo):
    root, _ = repo
    git("remote", "remove", "origin", cwd=root)
    return root


def test_guard_passes_a_commit_in_a_repo_without_an_origin(local_only):
    assert guard(local_only, "git commit -m x") == (0, "")


def test_guard_passes_a_repo_whose_only_remote_has_another_name(local_only):
    git("remote", "add", "backup", "/nowhere", cwd=local_only)
    assert guard(local_only, "git commit -m x") == (0, "")


def test_edit_hint_is_silent_in_a_repo_without_an_origin(local_only, tmp_path):
    assert fire(tmp_path, local_only / "README.md") is None


def test_push_hint_is_silent_in_a_repo_without_an_origin(local_only):
    assert after_bash(local_only, "git push backup main") is None


def test_push_hint_stays_for_a_repo_with_an_origin(repo):
    root, _ = repo
    assert "pr-flow -C <worktree> watch" in after_bash(root, "git push")


@pytest.fixture
def hook_with_a_hanging_git_remote(monkeypatch):
    """The hook in this process, where `git remote` times out without the wait and all other git is real."""
    spec = importlib.util.spec_from_file_location("protected_branch", HOOK)
    hook = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hook)
    real = hook.git

    def git_(d, *args):
        if args == ("remote",):
            raise subprocess.TimeoutExpired("git remote", 3)
        return real(d, *args)

    monkeypatch.setattr(hook, "git", git_)
    return hook


def test_guard_still_blocks_when_git_remote_times_out(repo, hook_with_a_hanging_git_remote):
    ev = {"cwd": str(repo[0]), "tool_name": "Bash", "tool_input": {"command": "git commit -m x"}}
    assert "pr-flow start" in hook_with_a_hanging_git_remote.block(ev)


def test_guard_still_blocks_a_bare_worktree_add_when_git_remote_times_out(repo, hook_with_a_hanging_git_remote):
    ev = {"tool_name": "Bash", "cwd": str(repo[0]), "tool_input": {"command": "git worktree add ../q"}}
    assert "pr-flow start" in hook_with_a_hanging_git_remote.block(ev)


def test_push_hint_stays_when_git_remote_times_out(repo, hook_with_a_hanging_git_remote):
    ev = {"cwd": str(repo[0]), "tool_name": "Bash", "tool_input": {"command": "git push"}}
    assert "pr-flow -C <worktree> watch" in hook_with_a_hanging_git_remote.push_hint(ev)


def test_guard_still_blocks_when_origin_head_is_unset(repo):
    root, _ = repo
    git("remote", "set-head", "origin", "--delete", cwd=root)
    assert guard(root, "git commit -m x")[0] == 2


def test_guard_ignores_other_tools_and_bad_stdin(repo):
    root, _ = repo
    ev = {"cwd": str(root), "hook_event_name": "PreToolUse", "tool_name": "Write", "tool_input": {"command": "git commit"}}
    assert subprocess.run([sys.executable, str(HOOK)], input=json.dumps(ev), text=True).returncode == 0
    p = subprocess.run([sys.executable, str(HOOK)], input="not json", text=True, capture_output=True)
    assert p.returncode == 0


@pytest.mark.parametrize(("command", "blocked"), [
    ("git stash", True), ("git stash push -m wip", True), ("git stash pop", True),
    ("git stash drop", True), ("git stash clear", True), ("git stash apply", True),
    ("git stash branch b", True),
    ("git stash list", False), ("git stash show -p", False), ("git stash create", False),
    ("git stash apply 1a2b3c", False), ("git stash apply --index 1a2b3c", False),
])
def test_guard_stash_rule_holds_in_any_worktree(repo, tmp_path, command, blocked):
    root, _ = repo
    wt = tmp_path / "wt"
    git("worktree", "add", "-q", "-b", "feat/s", str(wt), cwd=root)
    rc, err = guard(wt, command)
    assert (rc == 2) == blocked, err
    if blocked:
        assert "stash stack" in err


@pytest.mark.parametrize("cwd_is_main", [True, False])
def test_guard_blocks_bare_worktree_add_anywhere(repo, tmp_path, cwd_is_main):
    root, _ = repo
    wt = tmp_path / "wt"
    git("worktree", "add", "-q", "-b", "feat/w", str(wt), cwd=root)
    rc, err = guard(root if cwd_is_main else wt, f"git worktree add -b feat/q {tmp_path / 'q'}")
    assert rc == 2 and "pr-flow start" in err
    assert guard(root, "git worktree list")[0] == 0


def test_guard_passes_a_bare_worktree_add_in_a_repo_without_origin(local_only, tmp_path):
    """`pr-flow start` fetches from origin, so it can make no worktree there."""
    assert guard(local_only, f"git worktree add -b feat/q {tmp_path / 'q'}")[0] == 0


def test_guard_blocks_a_bare_worktree_add_in_another_repo_with_origin(repo, tmp_path):
    git("init", "-q", "-b", "main", "beside", cwd=tmp_path)
    assert guard(tmp_path / "beside", f"git -C {repo[0]} worktree add ../q")[0] == 2


def test_guard_blocks_a_bare_worktree_add_in_a_repo_it_cannot_resolve(local_only):
    assert guard(local_only, "cd $REPO && git worktree add ../q")[0] == 2


def after_bash(cwd, command):
    return hint_of(run_hook("PostToolUse", cwd, "Bash", {"command": command}))


@pytest.mark.parametrize("command", ["git push", "git -C /w push -u origin feat/x", "git commit -qm x && git push"])
def test_every_push_is_told_to_watch_before_reporting(tmp_path, command):
    hint = after_bash(tmp_path, command)
    assert hint and "pr-flow -C <worktree> watch" in hint and "PR head" in hint


@pytest.mark.parametrize("command", ["git status", "pr-flow -C /w watch", "echo push"])
def test_no_push_hint_for_other_commands(tmp_path, command):
    assert after_bash(tmp_path, command) is None


def test_guard_and_hint_work_in_repo_path_with_spaces(tmp_path):
    origin = tmp_path / "origin.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True)
    spaced = tmp_path / "my repo with spaces"
    subprocess.run(["git", "clone", "-q", str(origin), str(spaced)], check=True)
    git("config", "user.email", "t@example.com", cwd=spaced)
    git("config", "user.name", "t", cwd=spaced)
    (spaced / "README.md").write_text("hi\n")
    git("add", "README.md", cwd=spaced)
    git("commit", "-q", "-m", "init", cwd=spaced)
    assert guard(spaced, "git commit -m x")[0] == 2
    assert guard(tmp_path, f'git -C "{spaced}" commit -m x')[0] == 2
    assert guard(tmp_path, f'git -C"{spaced}" commit -m x')[0] == 2
    assert guard(tmp_path, f'cd "{spaced}" && git commit -m x')[0] == 2
    hint = fire(tmp_path, spaced / "README.md")
    assert hint and "pr-flow start" in hint


@pytest.mark.parametrize("command", [
    "git --no-pager commit -m x",
    "git --no-pager -c core.pager=cat reset --hard",
    "git pull --no-ff-only",
])
def test_guard_handles_global_flags_and_no_ff_only(repo, command):
    root, _ = repo
    assert guard(root, command)[0] == 2


def test_guard_handles_attached_dash_c_and_chained_cd(repo, tmp_path):
    root, _ = repo
    sub = root / "sub"
    sub.mkdir()
    assert guard(tmp_path, f"git -C{root} commit -m x")[0] == 2
    assert guard(tmp_path, f"cd {root.parent} && cd {root.name} && cd sub && git commit -m x")[0] == 2


def test_guard_and_push_hint_ignore_heredocs_and_multiline_strings(repo):
    root, _ = repo
    heredoc_cmd = "cat <<'EOF' > /dev/null\ngit worktree add ../x\ngit stash pop\ngit commit -m x\ngit push\nEOF\n"
    assert guard(root, heredoc_cmd)[0] == 0
    assert after_bash(root, heredoc_cmd) is None

    multiline_str = 'echo "line 1\ngit worktree add ../x\ngit stash pop\ngit push\n"'
    assert guard(root, multiline_str)[0] == 0
    assert after_bash(root, multiline_str) is None


@pytest.mark.parametrize("command", [
    "bash <<'EOF'\ngit commit -m x\nEOF",
    "sh -s <<EOF\ngit reset --hard HEAD~1\nEOF",
    "cat <<EOF | bash\ngit commit -m x\nEOF",
    'bash -c "git fetch && git commit -m x"',
    "/bin/sh -ec 'git reset --hard'",
    'eval "git commit -m x"',
    "eval git reset --hard",
])
def test_guard_sees_git_run_through_a_nested_shell(repo, command):
    root, _ = repo
    assert guard(root, command)[0] == 2


def test_guard_keeps_a_heredoc_written_to_a_script_file_ignored(repo, tmp_path):
    root, _ = repo
    assert guard(root, f"cat > {tmp_path}/x.sh <<'EOF'\ngit commit -m x\nEOF")[0] == 0


@pytest.mark.parametrize("command", [
    "x=$((1<<4))\ngit commit -m x",
    "(( y = 1 << 2 ))\ngit commit -m x",
    'echo "a\nb << c"\ngit commit -m x',
    "cat <<NEVER_CLOSED\ngit commit -m x",
])
def test_guard_reads_on_after_a_shift_or_an_unterminated_heredoc(repo, command):
    root, _ = repo
    assert guard(root, command)[0] == 2


def test_guard_resolves_an_absolute_cd_after_an_unresolvable_one(repo, tmp_path):
    root, _ = repo
    assert guard(tmp_path, f'cd "$SCRATCH" && ls; cd {root} && git commit -m x')[0] == 2
    assert guard(tmp_path, f"cd not-there-yet; git -C {root} commit -m x")[0] == 2


def test_hint_handles_session_id_with_slashes(repo, tmp_path):
    root, _ = repo
    hint = fire(tmp_path, root / "README.md", session="org/user/session-1")
    assert hint and "pr-flow start" in hint
    assert fire(tmp_path, root / "README.md", session="org/user/session-1") is None


@pytest.fixture
def two_repos(repo, tmp_path):
    """The session's cwd: repo A's main checkout. The work: a worktree of another repo, B."""
    a_root, _ = repo
    b_root = tmp_path / "b"
    subprocess.run(["git", "init", "-q", "-b", "main", str(b_root)], check=True)
    git("-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "init",
        cwd=b_root)
    b_wt = tmp_path / "b-wt"
    git("worktree", "add", "-q", "-b", "feat/b", str(b_wt), cwd=b_root)
    return a_root, b_wt


@pytest.mark.parametrize("command", [
    "git -C {b} commit -m x",
    "cd {b} && git commit -m x",
    "pushd {b} && git commit -m x",
    "git --work-tree={b} commit -m x",
    "git --work-tree {b} commit -m x",
    "GIT_DIR={b}/.git git commit -m x",
])
def test_guard_resolves_the_repo_a_command_names_not_the_session_cwd(two_repos, command):
    a_root, b_wt = two_repos
    assert guard(a_root, command.format(b=b_wt))[0] == 0


def test_guard_still_blocks_a_plain_commit_in_the_cwd_main_checkout(two_repos):
    a_root, b_wt = two_repos
    assert guard(a_root, "git commit -m x")[0] == 2
    assert guard(b_wt, f"git -C {a_root} commit -m x")[0] == 2
    assert guard(b_wt, f"pushd {a_root} && git commit -m x")[0] == 2


@pytest.mark.parametrize("command", [
    "if ! git diff --quiet; then git commit -am wip; fi",
    "for f in a b; do git checkout -- $f; done",
    "while true; do git reset --hard; break; done",
    "{ git reset --hard; }",
    "test -f x || { echo no; } && ! git clean -fd",
    "time git commit -m x",
    "command git commit -m x",
    "nohup git rebase origin/main",
    "exec git commit -m x",
    "env git commit -m x",
    "env -i FOO=1 git commit -m x",
    "timeout 60 git commit -m x",
    "timeout -k 5 --signal=KILL 60 git commit -m x",
    "FOO=1 timeout 60 env BAR=2 git commit -m x",
    "if true; then timeout 5 bash -c 'git commit -m x'; fi",
])
def test_guard_sees_git_behind_a_shell_keyword_or_wrapper(repo, command):
    root, _ = repo
    rc, err = guard(root, command)
    assert rc == 2 and "pr-flow start" in err


@pytest.mark.parametrize("command", [
    "if git diff --quiet; then git status; fi",
    "command -v git",
    "timeout 60 git fetch origin",
    "env GIT_DIR=/elsewhere/.git git commit -m x",  # names its repo in the environment: fail open
    "echo then git commit -m x",
    "git merge --ff-only origin/main",
])
def test_guard_allows_harmless_git_behind_a_keyword_or_wrapper(repo, command):
    root, _ = repo
    assert guard(root, command)[0] == 0


def test_guard_blocks_a_wrapped_stash_pop_in_any_worktree(repo):
    root, _ = repo
    assert run("start", "w", cwd=root).returncode == 0
    rc, err = guard(root / ".claude" / "worktrees" / "feat-w", "timeout 60 git stash pop")
    assert rc == 2 and "stash stack" in err


def test_guard_still_blocks_a_merge_that_is_not_fast_forward_only(repo):
    root, _ = repo
    assert guard(root, "git merge origin/main")[0] == 2


@pytest.mark.parametrize("command", [
    "/usr/bin/git commit -m x",                                     # git named by its path
    "/usr/bin/env FOO=1 /usr/bin/git commit -m x",                  # and a wrapper named by its path
    'echo "$(git commit -m x)"',                                    # a substitution inside double quotes
    "echo `git commit -m x`",
    'echo "$(echo "$1" | grep \'a"b\')"; git checkout -- README.md',   # quotes nested in a substitution
    'echo "$(cat <<\'EOF\'\nan odd " quote\nEOF\n)"; git commit -m x',   # a quote in a heredoc body
])
def test_guard_reads_every_quoting_context_in_one_pass(repo, command):
    root, _ = repo
    rc, err = guard(root, command)
    assert rc == 2 and "pr-flow start" in err


def test_a_quoted_snippet_in_a_commit_message_is_not_read_as_commands(repo, tmp_path):
    # The stash rule holds in every worktree, so a message quoting it used to block the commit.
    root, _ = repo
    wt = tmp_path / "wt"
    git("worktree", "add", "-q", "-b", "feat/y", str(wt), cwd=root)
    message = 'git commit -m "$(cat <<\'EOF\'\nquote the "old\ngit stash\nrule" here\nEOF\n)"'
    assert guard(wt, message)[0] == 0


def test_a_push_after_a_heredoc_with_a_quote_in_it_still_gets_the_hint(tmp_path):
    command = 'git commit -q -m "$(cat <<\'EOF\'\nit\'s "odd\nEOF\n)" && git push'
    assert "pr-flow -C <worktree> watch" in after_bash(tmp_path, command)



def started(tmp_path, wt, home, response=None, command="pr-flow -C /r start widget"):
    """The hook after `pr-flow start` printed its verdict, in a session that began in `home`."""
    said = f"{wt}\npr-flow: start ok {wt}\n"
    ev = {"session_id": "s1", "cwd": str(tmp_path), "hook_event_name": "PostToolUse", "tool_name": "Bash",
          "tool_input": {"command": command}, "tool_response": said if response is None else response(said)}
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    if home:
        env["CLAUDE_PROJECT_DIR"] = str(home)
    return hint_of(subprocess.run([sys.executable, str(HOOK)], input=json.dumps(ev), text=True,
                                  capture_output=True, env=env))


def linked_worktree(root, tmp_path, *files):
    wt = tmp_path / "linked wt"
    git("worktree", "add", "-q", "-b", "feat/widget", str(wt), cwd=root)
    for name in files:
        (wt / name).parent.mkdir(exist_ok=True)
        (wt / name).write_text("x\n")
    return wt


@pytest.mark.parametrize("files, told", [
    (["CLAUDE.md", "AGENTS.md", ".wiki/index.md"], "read {wt}/CLAUDE.md and grep {wt}/.wiki/index.md for"),
    (["AGENTS.md"], "loaded: read {wt}/AGENTS.md before editing"),
    ([".wiki/index.md"], "loaded: grep {wt}/.wiki/index.md for"),
])
def test_start_from_a_session_begun_elsewhere_names_the_repos_agent_files(repo, tmp_path, files, told):
    root, _ = repo
    wt = linked_worktree(root, tmp_path, *files)
    assert told.format(wt=wt) in started(tmp_path, wt, home=tmp_path)


def test_start_hint_survives_cd_and_reads_claudes_native_tool_response(repo, tmp_path):
    # `cd <repo> && pr-flow start` in an earlier or the same command: only the session's own
    # directory still says it began elsewhere. Claude sends {stdout, stderr}, the runners a string.
    root, _ = repo
    wt = linked_worktree(root, tmp_path, "CLAUDE.md")
    hint = started(tmp_path, wt, home=tmp_path, command=f"cd {root} && pr-flow start widget | tail -1",
                   response=lambda said: {"stdout": said.splitlines()[-1], "stderr": ""})
    assert f"read {wt}/CLAUDE.md" in hint


def test_start_hint_is_silent_when_the_session_already_loaded_the_repo(repo, tmp_path):
    root, _ = repo
    wt = linked_worktree(root, tmp_path, "CLAUDE.md")
    assert started(tmp_path, wt, home=tmp_path)
    for home in (root, wt, None):  # None: a harness that does not say where the session began
        assert started(tmp_path, wt, home=home) is None, home
    refused = lambda said: "pr-flow: uncommitted changes on main\n"  # noqa: E731
    assert started(tmp_path, wt, home=tmp_path, response=refused) is None
    (wt / "CLAUDE.md").unlink()
    assert started(tmp_path, wt, home=tmp_path) is None  # nothing to read
