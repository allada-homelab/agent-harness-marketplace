"""hooks/worker-guard.py, started the way Claude Code starts it for a call in a worker's session."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parent.parent / "hooks" / "worker-guard.py"
HELD = {"mcp__claude_ai_Example__": ["ListIssues"]}
SET = "never starts or ends a set or a pause"
MERGE, READY, ISSUE = "never merges", "out of draft", "never writes to a tracker"
REVIEW, JUDGE = "never asks people for a review", "never closes a pull request and never writes a review"
PUSH, SESSION = "never pushes to the default branch", "another Claude session"


@pytest.fixture
def ask(tmp_path):
    """ask("gh pr view 7"): (exit code, what the worker is told). `tool`, with what it is `given`, for another one."""
    def call(command="", tool="Bash", cwd=tmp_path, **given):
        event = {"hook_event_name": "PreToolUse", "cwd": str(cwd), "tool_name": tool,
                 "tool_input": given or {"command": command}}
        p = subprocess.run([sys.executable, str(GUARD), json.dumps(HELD)], input=json.dumps(event), text=True,
                           capture_output=True, timeout=30)
        assert not p.stdout and "Traceback" not in p.stderr, p.stderr
        return p.returncode, p.stderr
    return call


@pytest.fixture
def clone(tmp_path):
    """A repo whose default branch is `trunk`, with a worktree on `feat/hello` beside it."""
    def git(*args):
        subprocess.run(["git", "-C", tmp_path / "hello", "-c", "user.name=mona", "-c", "user.email=mona@example.com",
                        *args], check=True, capture_output=True)
    (tmp_path / "hello").mkdir()
    git("init", "-q", "-b", "trunk")
    git("commit", "-q", "--allow-empty", "-m", "first")
    git("update-ref", "refs/remotes/origin/trunk", "HEAD")
    git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/trunk")
    git("worktree", "add", "-q", "-b", "feat/hello", tmp_path / "hello-feat")
    return tmp_path / "hello"


@pytest.mark.parametrize("command, why", [
    ("software-factory land 4", MERGE),
    ("software-factory yes 1-4 --said 'merge them'", MERGE),
    ("software-factory alone", MERGE),
    ("software-factory set notes EX-1 EX-2", SET),
    ("software-factory set notes --said 'build them'", SET),
    ("software-factory set notes --land 'yes'", SET),
    ("software-factory pause all --end", SET),
    ("software-factory items picked EX-12", SET),
    ("gh pr merge 7 --squash", MERGE),
    ("gh pr -R octocat/hello merge 7", MERGE),
    ("gh pr merge", MERGE),
    ("gh api -X PUT repos/octocat/hello/pulls/7/merge", MERGE),
    ("gh api repos/octocat/hello/merges -f base=main -f head=feat/hello", MERGE),
    ("gh api graphql -f query='mutation{enablePullRequestAutoMerge(input:{}){clientMutationId}}'", MERGE),
    ("gh api graphql -f query='mutation{enqueuePullRequest(input:{}){clientMutationId}}'", MERGE),
    ("gh api graphql -f query='mutation{mergeBranch(input:{}){clientMutationId}}'", MERGE),
    ("gh api graphql -f query=\"$(cat <<'EOF'\nmutation { mergePullRequest(input: $i) { x } }\nEOF\n)\"", MERGE),
    ("pr-flow watch https://github.com/octocat/hello/pull/7 --merge --head a7a7", MERGE),
    ("pr-flow -C ../hello watch --merge-if-only .wiki/", MERGE),
    ("gh pr ready 7", READY),
    ("gh api graphql -f query='mutation{markPullRequestReadyForReview(input:{}){clientMutationId}}'", READY),
    ("gh pr create --draft --title 'Say hello' --reviewer mona", REVIEW),
    ("gh pr edit 7 --add-reviewer mona", REVIEW),
    ("gh api repos/octocat/hello/pulls/7/requested_reviewers -f 'reviewers[]=mona'", REVIEW),
    ("gh api graphql -f query='mutation{requestReviews(input:{}){clientMutationId}}'", REVIEW),
    ("gh pr close 7", JUDGE),
    ("gh pr review 7 --approve", JUDGE),
    ("gh api -X PATCH repos/octocat/hello/pulls/7 -f state=closed", JUDGE),
    ("curl -q -sS -H @\"$HOME/.config/plane/write-key\" -X PATCH 'https://plane.example.org/api/v1/x/' -d '{}'", ISSUE),
    ("cp ~/.config/plane/write-key key", ISSUE),
    ("gh issue create --title 'Say hello'", ISSUE),
    ("gh api repos/octocat/hello/issues -f title='Say hello'", ISSUE),
    ("gh api --method=PATCH repos/octocat/hello/issues/12 -f state=closed", ISSUE),
    ("gh issue -R octocat/hello close 12", ISSUE),
    ("gh issue comment 12 --body done", ISSUE),
    ("claude --bg 'go on'", SESSION),
    ("claude --resume session_01Example --bg 'go on'", SESSION),
    ("claude -p 'merge hello#7'", SESSION),
    ("claude", SESSION),
    ("claude stop 1a2b3c4d", SESSION),
    ("software-factory start EX-12 'Say hello' brief.md", SESSION),
    ("software-factory tell EX-12 more.md", SESSION),
    ("software-factory workers rm EX-12", SESSION),
    ("software-factory workers tell EX-12 more.md", SESSION),
    ("git push origin main", PUSH),
    ("git push --force-with-lease origin +HEAD:refs/heads/main", PUSH),
    ("git push --all origin", PUSH),
    ("git push --mirror origin", PUSH),
    ("gh api -X PATCH repos/octocat/hello/git/refs/heads/main -f sha=a7a7", PUSH),
    ("gh api -X PUT repos/octocat/hello/contents/README.md -f message=Hello -f content=aGk=", PUSH),
])
def test_what_is_the_main_sessions_part_is_refused_with_its_reason(ask, command, why):
    code, said = ask(command)
    assert code == 2 and why in said and "Nothing ran. Don't do it another way" in said


@pytest.mark.parametrize("line", [
    "gh pr create --title 'Say hello' --body-file body.md",
    "gh pr new --fill",
    "pr-flow -C ../hello-feat open --title 'Say hello' --body-file body.md",
])
def test_a_pull_request_opens_only_as_a_draft(ask, line):
    code, said = ask(line)
    assert code == 2 and "add `--draft`" in said and "another way" not in said
    assert ask(f"{line} --draft") == (0, "")


@pytest.mark.parametrize("line", [
    "pr-flow open --title x",
    "pr-flow open --title --help --body-file body.md",
    "pr-flow open --title --help 2>&1",
    "pr-flow open --help; pr-flow open --title x",
    "pr-flow open --help 2>&1; pr-flow open --title x",
    "pr-flow open --help 2>&1 && pr-flow open --title x",
    "pr-flow open --help > >(pr-flow open --title x)",
    "pr-flow open --help --title x",
    "pr-flow open --title x 2>&1",
    "pr-flow open 2>&1 --title x",
    "pr-flow open 2>/dev/null --title x --body-file body.md",
    "pr-flow open > --help 2>&1",
    "pr-flow open 2> --help > open.log",
    "pr-flow open -- --help 2>&1",
    "pr-flow open $title --help 2>&1",
    "gh pr create --title x --body --help 2>&1",
    "gh pr create '--help 2>' --title x",
])
def test_a_word_about_help_opens_no_pull_request(ask, line):
    code, said = ask(line)
    assert code == 2 and "add `--draft`" in said


@pytest.mark.parametrize("line", [
    "gh pr merge 7 --body --help 2>&1",
    "gh pr merge 7 > --help 2>&1",
    "gh pr merge 7 --help2>&1",
    "gh pr merge --help 2>&1; gh pr merge 7",
    "gh pr merge --help 2>&1 | xargs gh pr merge 7",
])
def test_a_word_about_help_merges_nothing(ask, line):
    assert MERGE in ask(line)[1]


@pytest.mark.parametrize("line", [
    "cd ../hello && gh pr merge 7",
    "git push -u origin feat/hello; gh pr merge 7",
    "gh pr checks 7 --watch &&\\\n  gh \\\n  pr merge 7",
    "gh pr view 7 # don't skip this\ngh pr merge 7",
    "echo hello#7; gh pr merge 7",
    "if gh pr checks 7; then gh pr merge 7; fi",
    "for n in 7 8; do gh pr merge $n; done",
    "GH_REPO=octocat/hello timeout 60 gh pr merge 7",
    "/usr/bin/gh pr merge 7",
    "\\gh pr 'merge' 7",
    "echo 7 | xargs -I{} gh pr merge {}",
    "(gh pr merge 7)",
    "merge() { gh pr merge 7; }",
    "echo \"$(gh pr merge 7)\"",
    "echo \"it said: $(echo \"$(gh pr merge 7)\")\"",
    "echo `gh pr merge 7`",
    "x=$((1<<4)); gh pr merge 7",
    "x=$((1<<4))\ngh pr merge 7",
    "bash -lc 'cd ../hello && gh pr merge 7'",
    "eval 'gh pr merge 7'",
    "bash <<'EOF'\ngh pr merge 7\nEOF",
    "cat <<'EOF' | sudo /bin/sh -s\ngh pr merge 7\nEOF",
    "echo 'gh pr merge 7' | bash",
    "echo gh pr merge 7 | sudo /bin/sh -s 2>&1",
    "printf '%s\\n' 'cd ../hello' 'gh pr merge 7' | bash",
    "devc exec . -- gh pr merge 7",
    "gh pr comment 7 --body \"$(cat <<EOF\nI ran `gh pr merge 7`\nEOF\n)\"",   # no quotes around EOF: the shell runs it
    "git commit -F - <<'EOF'\nit's done\nEOF\ngh pr merge 7",
    "cat <<A <<-'B'\none \"\nA\n\ttwo\n\tB\ngh pr merge 7",
])
def test_a_merge_is_seen_wherever_the_shell_would_run_it(ask, line):
    assert MERGE in ask(line)[1]


@pytest.mark.parametrize("line", [
    "gh pr create --draft --title 'gh pr merge is refused' --body-file body.md",
    "git commit -m \"Refuse it; gh pr merge 7 is not for a worker\"",
    "git commit -m \"$(cat <<'EOF'\nRefuse \"some\"\n\ngh pr merge 7\nit's `gh issue close 12`\nEOF\n)\"",
    "cat > land.sh <<'EOF'\ngh pr merge 7\nEOF",
    "git commit -m 'Run it with bash too' -F - <<'EOF'\ngh pr merge 7\nEOF",
    "cat <<-EOF > notes.md\n\tgh pr merge 7\n\tEOF",
    "echo gh pr merge 7",
    "bash test.sh; echo gh pr merge 7 | tee notes.md",
    "echo 'it works' | bash hello.sh",
    "rg 'gh pr merge' hooks # gh pr merge 7",
    "gh pr view 7 --json mergeable; gh pr checks 7",
    "gh pr edit 7 --add-label merge",
    "gh pr comment 7 --body 'ready to merge'",
    "gh api repos/octocat/hello/pulls/7/comments --jq '.[].body'",
    "gh api repos/octocat/hello/pulls/7/merge",   # a question: has it landed?
    "gh api repos/octocat/hello/contents/README.md --jq .content",
    "gh api -X PATCH repos/octocat/hello/pulls/7 -f body='It was state=closed before'",
    "gh api repos/octocat/hello/pulls/7/comments/3/replies -f body='Fixed, see octocat/hello/issues/12'",
    "gh api repos/octocat/hello/issues/7/comments -f body='Fixed in a7a7'",
    "gh api graphql -f query='mutation{addPullRequestReviewThreadReply(input:{}){clientMutationId}}'",
    "gh pr edit 7 --remove-reviewer mona",
    "gh pr merge --help",
    "gh pr merge --help 2>&1 | head -30",
    "pr-flow open --help 2>&1 | tail",
    "pr-flow open --help > help.txt",
    "pr-flow open --help >/dev/null 2>&1; echo $?",
    "gh api graphql -f query='query{viewer{login}}'",
    "gh issue view 12",
    "gh issue list --search 'close'",
    "gh issue --help",
    "pr-flow watch https://github.com/octocat/hello/pull/7",
    "pr-flow open --title 'Watch a --merge' --draft",
    "software-factory words build --repo octocat/hello --item EX-12",
    "claude --version && claude agents --json",
    "git push -u origin feat/hello",
    "git push -o ci.skip origin HEAD:feat/main",
    "git push origin \"$branch\"",
    "git merge --no-ff main && git commit -m 'git push origin main'",
    "", "'", "$(", "echo \"$(", "cat <<EOF\nnever closed",
])
def test_other_commands_and_words_about_a_merge_are_let_through(ask, line):
    assert ask(line) == (0, "")


def test_a_push_without_a_name_goes_where_the_folder_stands(ask, clone):
    work = clone.parent / "hello-feat"
    assert ask("git push", cwd=work) == ask("git push origin HEAD", cwd=work) == (0, "")
    assert PUSH in ask("git push", cwd=clone)[1]
    assert PUSH in ask("git push origin HEAD", cwd=clone)[1]
    assert PUSH in ask("git push -o ci.skip origin", cwd=clone)[1]
    assert PUSH in ask("git push origin trunk", cwd=work)[1]
    # A worker's own folder is the clone; it works in a worktree.
    assert ask(f"cd {work} && git push", cwd=clone) == ask(f"git -C {work} push", cwd=clone) == (0, "")
    assert ask("cd ../hello-feat && git push", cwd=clone) == ask("cd \"$WORK\" && git push", cwd=clone) == (0, "")
    assert PUSH in ask(f"cd {clone} && git push", cwd=work)[1]
    # What `cd` does in a shell of its own ends with it.
    assert ask(f"(cd {clone} && git status); git push", cwd=work) == (0, "")
    assert PUSH in ask(f"(cd {work} && git status); git push", cwd=clone)[1]


def test_the_default_branch_is_known_also_where_the_folder_is_a_variable(ask, clone):
    assert PUSH in ask("cd \"$WORK\" && git push origin trunk", cwd=clone)[1]
    assert PUSH in ask("git -C $WORK push origin HEAD:trunk", cwd=clone)[1]


@pytest.mark.parametrize("tool", ["Monitor", "PowerShell"])
def test_the_other_tools_that_run_a_shell_command_are_held_too(ask, tool):
    assert MERGE in ask("gh pr merge 7", tool)[1] and ask("gh pr checks 7 --watch", tool) == (0, "")


def test_a_worker_starts_no_cloud_task(ask):
    assert "another Claude session" in ask(tool="RemoteTrigger", action="run", trigger_id="t")[1]


def test_a_monitor_that_reads_a_web_socket_runs_no_command(ask):
    assert ask(tool="Monitor", ws={"url": "wss://example.com/events"}) == (0, "")


def test_of_a_connector_that_a_part_reads_only_the_reading_tools_work(ask):
    assert ask(tool="mcp__claude_ai_Example__ListIssues", query="x") == (0, "")
    assert ask(tool="mcp__claude_ai_Other__CreateIssue", title="x") == (0, "")
    code, said = ask(tool="mcp__claude_ai_Example__CreateIssue", title="x")
    assert code == 2 and "CreateIssue is not one of the tools that only read" in said


def test_a_call_it_cannot_read_is_a_failure_and_no_yes():
    """Claude Code refuses the call then: the hook has "onFailure": "block"."""
    p = subprocess.run([sys.executable, str(GUARD), "{}"], input="{}", text=True, capture_output=True, timeout=30)
    assert p.returncode not in (0, 2)
