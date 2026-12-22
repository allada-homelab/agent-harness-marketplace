import json
import os
import shutil
import statistics
import subprocess
import sys
import time

from okf_testlib import GOOD_BODY, GOOD_META, concept, git, hook, okf, run


def ctx(r):
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]


def test_session_start_injects_the_digest_and_rebuilds_the_index(repo):
    concept(repo, "pnpm-peer-trap")
    r = hook(repo, "hook-session-start", {"session_id": "s1", "cwd": str(repo)})
    assert r.returncode == 0, r.stderr
    text = ctx(r)
    assert text.startswith("okf-wiki:digest v1 · .wiki/ · 1 concepts")
    assert "pnpm-peer-trap" in text
    assert (repo / ".wiki/index.md").exists()



def test_session_start_leaves_a_shared_main_checkout_untouched(repo, tmp_path):
    concept(repo, "pnpm-peer-trap")
    run(repo, "index")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")
    (repo / ".wiki/index.md").write_text("stale\n")
    git(repo, "worktree", "add", "-q", str(tmp_path / "wt"))
    r = hook(repo, "hook-session-start", {"session_id": "s1", "cwd": str(repo)})
    assert r.returncode == 0, r.stderr
    assert "pnpm-peer-trap" in ctx(r)
    assert (repo / ".wiki/index.md").read_text() == "stale\n"


def test_session_start_does_not_rewrite_a_clean_committed_index(repo):
    concept(repo, "pnpm-peer-trap")
    run(repo, "index")
    index = repo / ".wiki/index.md"
    old = index.read_text().replace("okf_version: ", "okf_version: \"0.1\"  # ", 1)  # an older okf.py wrote it
    assert old != index.read_text()
    index.write_text(old)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")
    r = hook(repo, "hook-session-start", {"session_id": "s1", "cwd": str(repo)})
    assert r.returncode == 0, r.stderr
    assert "pnpm-peer-trap" in ctx(r)
    assert index.read_text() == old
    status = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"], capture_output=True, text=True)
    assert status.stdout == ""


def test_session_start_is_silent_without_a_bundle_or_in_a_subagent(repo, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    git(plain, "init", "-q")
    for r in (hook(plain, "hook-session-start", {"cwd": str(plain)}),
              hook(repo, "hook-session-start", {"cwd": str(repo), "agent_id": "sub"})):
        assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
    concept(repo, "a")
    r = hook(repo, "hook-session-start", {"cwd": str(repo), "agent_id": "sub"})
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_session_start_fails_open_and_loud(repo):
    (repo / ".wiki" / "index.md").mkdir()  # write_indexes will hit a directory
    concept(repo, "a")
    r = hook(repo, "hook-session-start", {"cwd": str(repo)})
    assert r.returncode == 0 and r.stdout == ""
    assert r.stderr.startswith("okf-wiki: hook_session_start failed:")


def test_reflect_becomes_due_after_twenty_sessions(repo):
    concept(repo, "a")
    for _ in range(19):
        assert "reflect due" not in ctx(hook(repo, "hook-session-start", {"cwd": str(repo)})).splitlines()[0]
    assert "reflect due" in ctx(hook(repo, "hook-session-start", {"cwd": str(repo)})).splitlines()[0]
    run(repo, "stats", "--mark")
    assert "reflect due" not in ctx(hook(repo, "hook-session-start", {"cwd": str(repo)})).splitlines()[0]


def stop(repo, sid="s1", **extra):
    r = hook(repo, "hook-stop", {"session_id": sid, "cwd": str(repo), **extra})
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout) if r.stdout.strip() else None


def test_stop_nudges_once_when_the_tree_gets_dirty(repo):
    concept(repo, "a")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")
    assert stop(repo) is None                       # clean tree: nothing to capture
    (repo / "src/app.py").write_text("changed\n")
    out = stop(repo)
    assert out["decision"] == "block" and out["reason"].startswith(okf.NUDGE)
    assert stop(repo) is None                       # already nudged for this dirt


def test_stop_nudges_again_after_a_commit(repo):
    concept(repo, "a")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")
    stop(repo)
    (repo / "src/app.py").write_text("changed\n")
    git(repo, "commit", "-qam", "fix")
    assert stop(repo)["decision"] == "block"
    assert stop(repo) is None


def test_stop_ignores_wiki_only_changes_loops_and_subagents(repo):
    concept(repo, "a")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")
    stop(repo)
    concept(repo, "b")                              # the capture itself: no capture nudge,
    assert stop(repo)["reason"].startswith("okf-wiki: .wiki/ has uncommitted")  # only the commit reminder
    (repo / "src/app.py").write_text("changed\n")
    assert stop(repo, stop_hook_active=True) is None
    assert stop(repo, agent_id="sub") is None


def test_stop_state_is_per_session(repo):
    concept(repo, "a")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")
    (repo / "src/app.py").write_text("changed\n")
    assert stop(repo, sid="one")["decision"] == "block"
    assert stop(repo, sid="two")["decision"] == "block"


def test_stop_keeps_state_out_of_the_repo(repo, tmp_path):
    concept(repo, "a")
    (repo / "src/app.py").write_text("changed\n")
    stop(repo)
    assert list((tmp_path / "state" / "okf-wiki").rglob("session-s1.json"))
    assert not list(repo.rglob("session-*.json"))


def median_seconds(fn, n=5):
    samples = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - t)
    return statistics.median(samples)


def test_hooks_are_fast(repo, tmp_path):
    # Spec budgets: <50 ms without a bundle, <500 ms at 250 concepts. Thresholds here carry
    # CI headroom (interpreter start dominates); a regression past them is a real defect.
    plain = tmp_path / "plain"
    plain.mkdir()
    git(plain, "init", "-q")
    r = hook(plain, "hook-session-start", {"cwd": str(plain)})
    assert (r.returncode, r.stderr) == (0, "")  # the timed path is the real hook, not an argparse error
    assert median_seconds(lambda: hook(plain, "hook-session-start", {"cwd": str(plain)})) < 0.25
    for i in range(250):
        concept(repo, f"c{i:03d}", meta=f"type: gotcha\ntitle: T{i}\ndescription: claim {i}\n"
                "verified:\n  - {by: okf-wiki/haiku, at: 2026-01-01T00:00:00Z, commit: "
                + okf.head_commit(repo) + "}\n")
    assert ctx(hook(repo, "hook-session-start", {"cwd": str(repo)})).startswith("okf-wiki:digest v1 · .wiki/ · 250")
    assert median_seconds(lambda: hook(repo, "hook-session-start", {"cwd": str(repo)}), n=3) < 1.5


def test_hooks_work_in_a_repo_with_no_commits(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    r = tmp_path / "fresh"
    r.mkdir()
    git(r, "init", "-q")
    (r / ".wiki").mkdir()
    (r / "src").mkdir()
    (r / "src" / "app.py").write_text("def resolve_peers():\n    return 1\n")
    concept(r, "a")
    out = hook(r, "hook-session-start", {"cwd": str(r)})
    assert out.returncode == 0 and ctx(out).startswith("okf-wiki:digest v1")
    assert hook(r, "hook-stop", {"session_id": "s", "cwd": str(r)}).returncode == 0
    assert "git rev-parse HEAD failed" in run(r, "stamp", "a", "--by", "okf-wiki/haiku", "--verified").stdout


def test_hooks_find_the_bundle_from_a_subdirectory(repo):
    concept(repo, "a")
    r = hook(repo, "hook-session-start", {"cwd": str(repo / "src")})
    assert ctx(r).startswith("okf-wiki:digest v1 · .wiki/ · 1 concepts")


def test_stop_sees_untracked_files_with_spaces(repo):
    concept(repo, "a")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")
    stop(repo)
    (repo / "my notes.txt").write_text("x")
    assert stop(repo)["decision"] == "block"


def start(repo, sid="s1"):
    r = hook(repo, "hook-session-start", {"session_id": sid, "cwd": str(repo)})
    assert r.returncode == 0 and r.stderr == "", r.stderr


def test_a_tree_dirty_before_the_session_does_not_nudge_until_it_changes(repo):
    concept(repo, "a")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")
    (repo / "src/app.py").write_text("someone else's edit\n")
    start(repo)
    assert stop(repo) is None                       # a question-only session
    (repo / "src/app.py").write_text("this session's edit\n")
    assert stop(repo)["decision"] == "block"


def test_a_commit_in_the_first_turn_nudges(repo):
    concept(repo, "a")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")
    start(repo)
    (repo / "src/app.py").write_text("fixed\n")
    git(repo, "commit", "-qam", "fix")
    assert stop(repo)["decision"] == "block"


def test_corrupt_state_files_do_not_break_the_hooks(repo, tmp_path):
    concept(repo, "a")
    start(repo)
    for f in (tmp_path / "state" / "okf-wiki").rglob("*.json"):
        f.write_text("{trunc")
    r = hook(repo, "hook-session-start", {"session_id": "s1", "cwd": str(repo)})
    assert r.stderr == "" and ctx(r).startswith("okf-wiki:digest v1")
    (repo / "src/app.py").write_text("changed\n")
    assert stop(repo)["decision"] == "block"


def commit_as(repo, email, msg, date=None, path="src/app.py"):
    env = {"GIT_COMMITTER_DATE": date, "GIT_AUTHOR_DATE": date} if date else {}
    (repo / path).write_text(msg + "\n")
    subprocess.run(["git", "-C", str(repo), "-c", f"user.email={email}", "commit", "-qam", msg],
                   check=True, env={**os.environ, **env})


def committed_wiki(repo, *ids):
    for cid in ids:
        concept(repo, cid)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "wiki")


def test_checkout_and_pull_do_not_nudge(repo):
    committed_wiki(repo, "a")
    git(repo, "checkout", "-qb", "feature")
    commit_as(repo, "t@example.com", "old work", date="2026-01-01T00:00:00Z")
    git(repo, "checkout", "-q", "main")
    git(repo, "checkout", "-qb", "upstream")
    commit_as(repo, "someone@else.io", "their work")
    git(repo, "checkout", "-q", "main")
    start(repo)
    git(repo, "checkout", "-q", "feature")          # a branch with work from before the session
    assert stop(repo) is None
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--ff-only", "upstream")  # a pull of someone else's commit
    assert stop(repo) is None
    commit_as(repo, "t@example.com", "mine")        # this session's own commit still nudges
    assert stop(repo)["decision"] == "block"


def test_the_nudge_can_be_switched_off(repo):
    committed_wiki(repo, "a")
    start(repo)
    (repo / "src/app.py").write_text("changed\n")
    r = hook(repo, "hook-stop", {"session_id": "s1", "cwd": str(repo)}, env={"OKF_WIKI_NUDGE": "off"})
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")


def test_a_turn_ending_on_a_decision_menu_is_not_re_woken(repo):
    committed_wiki(repo, "a")
    start(repo)
    (repo / "src/app.py").write_text("changed\n")
    assert stop(repo, last_assistant_message="Done.\n\n## 🔀 Decisions\n1. Merge now?") is None
    assert stop(repo, last_assistant_message="Done.\n\n**⚡ Quick answers**\n- A or B?") is None
    assert stop(repo)["reason"].startswith(okf.NUDGE)  # deferred to the next stop, not dropped


def test_the_nudge_leaves_re_verification_to_the_next_sessions_digest(repo):
    committed_wiki(repo, "a")
    run(repo, "stamp", "a", "--by", "okf-wiki/haiku", "--verified")
    git(repo, "commit", "-qam", "verify a")
    start(repo)
    commit_as(repo, "t@example.com", "edit a's anchor file")
    assert stop(repo)["reason"] == okf.NUDGE      # no in-session re-verify list to fan out on
    assert "⚠ [gotcha] a" in ctx(hook(repo, "hook-session-start", {"session_id": "s2", "cwd": str(repo)}))


def test_real_work_nudges_once_not_again_when_committed(repo):
    committed_wiki(repo, "a")
    start(repo)
    (repo / "src/app.py").write_text("def resolve_peers():\n    return 9\n")
    assert stop(repo)["reason"] == okf.NUDGE
    git(repo, "commit", "-qam", "fix")
    assert stop(repo) is None                     # the same work, now committed
    (repo / "src/more.py").write_text("x = 1\n")
    assert stop(repo) is None                     # more work on a branch already nudged


def test_work_on_another_branch_gets_its_own_nudge(repo):
    committed_wiki(repo, "a")
    start(repo)
    commit_as(repo, "t@example.com", "fix")
    assert stop(repo)["decision"] == "block"
    git(repo, "checkout", "-qb", "next")
    commit_as(repo, "t@example.com", "next fix")
    assert stop(repo)["decision"] == "block"


def publish(repo, tmp_path):
    """Give the repo an `origin` whose main is the current main."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(repo, "remote", "add", "origin", str(origin))
    git(repo, "push", "-q", "-u", "origin", "main")


def test_merging_in_an_advanced_main_does_not_nudge(repo, tmp_path):
    committed_wiki(repo, "a")
    publish(repo, tmp_path)
    git(repo, "checkout", "-qb", "feature")
    start(repo)
    git(repo, "checkout", "-q", "main")
    commit_as(repo, "t@example.com", "another session's work")  # same email, during this session
    git(repo, "push", "-q", "origin", "main")
    git(repo, "checkout", "-q", "feature")
    git(repo, "merge", "-q", "--no-ff", "--no-edit", "origin/main")
    assert stop(repo) is None
    commit_as(repo, "t@example.com", "this session's work")     # the branch's own work still nudges
    assert stop(repo)["decision"] == "block"


def test_a_pins_only_commit_does_not_nudge(repo):
    (repo / "modules.tsv").write_text("okf-wiki\tv0.2.67\t3f2a9c1\tclaude=on\n")
    committed_wiki(repo, "a")
    start(repo)
    (repo / "modules.tsv").write_text("okf-wiki\tv0.2.68\t8b0e4d7\tclaude=on\n")
    git(repo, "commit", "-qam", "bump the pin")
    assert stop(repo) is None


def test_a_pins_only_edit_left_uncommitted_does_not_nudge(repo):
    (repo / "package.json").write_text('{"version": "0.1.12"}\n')
    committed_wiki(repo, "a")
    start(repo)
    (repo / "package.json").write_text('{"version": "0.1.13"}\n')
    assert stop(repo) is None


def test_a_wiki_only_commit_does_not_nudge(repo):
    committed_wiki(repo, "a")
    start(repo)
    concept(repo, "b")
    run(repo, "index")                            # a capture's stamp/index regenerates the index
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "capture b")
    assert stop(repo) is None


def test_wiki_left_uncommitted_after_the_work_is_committed_gets_one_reminder(repo):
    committed_wiki(repo, "a")
    start(repo)
    commit_as(repo, "t@example.com", "fix")
    assert stop(repo)["reason"].startswith(okf.NUDGE)  # the capture nudge
    concept(repo, "b")                             # the scribe lands after the commit
    reason = stop(repo)["reason"]
    assert reason.startswith("okf-wiki: .wiki/ has uncommitted") and "commit" in reason
    assert stop(repo) is None


def test_a_scribes_unfilled_skeleton_is_not_nudged_to_commit(repo):
    committed_wiki(repo, "a")
    start(repo)
    commit_as(repo, "t@example.com", "fix")
    assert stop(repo)["reason"].startswith(okf.NUDGE)          # the capture nudge
    skeleton = GOOD_BODY.replace("Import fails at runtime.[^s1]", "<fill: symptom>")
    concept(repo, "b", body=skeleton)                          # the scribe's in-flight skeleton
    assert stop(repo) is None                                  # no nudge while it still fails validate
    assert stop(repo) is None                                  # stays silent, never blocks the turn
    concept(repo, "b")                                         # the scribe finishes filling it in
    reason = stop(repo)["reason"]
    assert reason.startswith("okf-wiki: .wiki/ has uncommitted") and "commit" in reason
    assert stop(repo) is None


def test_a_wiki_git_tracks_but_the_tree_lacks_is_loud(repo):
    committed_wiki(repo, "a")
    shutil.rmtree(repo / ".wiki")
    r = hook(repo, "hook-session-start", {"session_id": "s1", "cwd": str(repo)})
    assert r.returncode == 0 and "WIKI MISSING" in ctx(r)


def test_resume_and_compact_do_not_count_toward_reflect(repo):
    concept(repo, "a")
    def first(src):
        return ctx(hook(repo, "hook-session-start", {"cwd": str(repo), "source": src})).splitlines()[0]

    for _ in range(19):
        assert "reflect due" not in first("startup")
    for src in ("resume", "compact") * 3:
        assert "reflect due" not in first(src)
    assert "reflect due" in first("startup")


HINT = os.path.join(os.path.dirname(__file__), "..", "skills", "wiki", "edit-hint.py")


def hint(repo, event):
    return subprocess.run([sys.executable, HINT], input=json.dumps(event), capture_output=True, text=True,
                          cwd=repo)


def pre_edit(repo, path, sid="s1"):
    r = hint(repo, {"session_id": sid, "cwd": str(repo), "tool_input": {"file_path": str(repo / path)}})
    assert r.returncode == 0 and r.stderr == "", r.stderr
    return json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"] if r.stdout.strip() else None


def test_pre_edit_surfaces_concepts_naming_the_path_once_per_session(repo):
    concept(repo, "pnpm-peer-trap")
    text = pre_edit(repo, "src/app.py")
    assert "src/app.py" in text and "- pnpm-peer-trap:" in text
    assert pre_edit(repo, "src/app.py") is None                 # once per path per session
    assert "pnpm-peer-trap" in pre_edit(repo, "src/app.py", sid="s2")
    assert pre_edit(repo, "src/other.py") is None               # no concept names it
    assert pre_edit(repo, ".wiki/pnpm-peer-trap.md") is None


def test_pre_edit_is_silent_without_a_bundle_or_session(repo, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    git(plain, "init", "-q")
    (plain / "a.py").write_text("x\n")
    for r in (hint(plain, {"session_id": "s", "cwd": str(plain), "tool_input": {"file_path": str(plain / "a.py")}}),
              hint(repo, {"cwd": str(repo), "tool_input": {"file_path": str(repo / "src/app.py")}})):
        assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
    concept(repo, "a")
    assert pre_edit(repo, "src/app.py", sid="") is None         # an empty id is no id


def test_pre_edit_ignores_deprecated_concepts(repo):
    concept(repo, "old", meta=GOOD_META + "status: deprecated\n")
    assert pre_edit(repo, "src/app.py") is None


def pushed_branch(repo, tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "-u", "origin", "main")


def test_a_pushed_branch_without_a_capture_gets_one_more_reminder(repo, tmp_path):
    committed_wiki(repo, "a")
    pushed_branch(repo, tmp_path)
    start(repo)
    (repo / "src/app.py").write_text("def resolve_peers():\n    return 9\n")
    assert stop(repo)["reason"] == okf.NUDGE
    git(repo, "commit", "-qam", "fix")
    assert stop(repo) is None                                    # committed, not pushed yet
    git(repo, "push", "-q")
    assert stop(repo)["reason"] == okf.RENUDGE
    assert stop(repo) is None                                    # once per branch


def test_a_capture_after_the_nudge_silences_the_push_reminder(repo, tmp_path):
    committed_wiki(repo, "a")
    pushed_branch(repo, tmp_path)
    start(repo)
    (repo / "src/app.py").write_text("def resolve_peers():\n    return 9\n")
    assert stop(repo)["reason"] == okf.NUDGE
    concept(repo, "b")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "fix and capture")
    git(repo, "push", "-q")
    assert stop(repo) is None
