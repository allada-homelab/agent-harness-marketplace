"""`score`, `misses`, `lessons` and `replay`: what became of a review, on the world of test_dual_review_command.py."""

import importlib
import json
import shutil
import sys
from pathlib import Path

import pytest
from test_dual_review_command import CLAUDE, GH, MODULE, URL, blocking, finding, saved, verdict, world  # noqa: F401

LATER = "2099-01-01T00:00:00Z"
GH_COMMENTS = GH.replace('{"defaultBranchRef": {"name": "main"}}', '{"defaultBranchRef": {"name": "main"}, "nameWithOwner": "acme/shop"}').replace(
    'elif args[0] == "api" and "--method"', 'elif "/pulls/7/comments" in " ".join(args): show(json.loads((root / "threads.json").read_text()))\nelif args[0] == "api" and "--method"')


def thread(number, body, answer=None, login="me", by="ann", at=LATER, line=1, hunk="@@ -1,4 +1,4 @@\n-1\n+one", review=5):
    """A comment on a line of PR 7, and what its author answered."""
    first = {"id": number, "in_reply_to_id": None, "body": body, "path": "app.txt", "original_line": line, "diff_hunk": hunk, "created_at": "2026-01-01T00:00:00Z",
             "html_url": f"{URL}#discussion_r{number}", "pull_request_review_id": review, "user": {"login": login}}
    reply = {**first, "id": number + 1000, "in_reply_to_id": number, "body": answer, "created_at": at, "user": {"login": by}}
    return [first, reply] if answer else [first]


def github(world, *threads):
    world.write("gh/threads.json", [comment for pair in threads for comment in pair])


@pytest.fixture
def reviewed(world):
    """A posted review with a blocker of Claude's and a minor finding of the peer's."""
    (world.root / "bin/gh").write_text(GH_COMMENTS)
    world.found([finding("A-1")], [finding("B-1", "non-blocking", line=40, category="performance")])
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"))
    world.call("start", URL)
    world.pairs()
    world.call("next", world.run)
    world.decide(**{"A-1": blocking(comment="It breaks here."), "B-1": blocking("non-blocking", comment="It is slow here.")})
    world.call("finish", world.run)
    mine = [comment["body"] for comment in world.posted["comments"]]
    assert ["[Blocking" in mine[0], "[Non-blocking" in mine[1]] == [True, True]
    world.mine = mine
    return world


def row(out, name):
    """A line of the table as {column: count}; only `all`, a month and a model have the first and last column."""
    cells = next(line for line in out.splitlines() if line[10:34].strip() == name).split()[-7:]
    return dict(zip(("reviews", "fixed", "agreed", "declined", "unclear", "no answer", "missed"), cells))


# ── score ──
def test_the_score_counts_answers_per_model_finder_and_category(reviewed):
    github(reviewed, thread(1, reviewed.mine[0], "Not a bug: nobody calls it."), thread(2, reviewed.mine[1], "Fixed in 1234567.", line=40),
           thread(3, "my own remark, not from a review", "Fixed.", review=9), thread(4, "a miss", "Good catch, fixed.", login="bot", line=20))
    out = reviewed.call("score")
    assert row(out, "all") == {"reviews": "1", "fixed": "1", "agreed": "0", "declined": "1", "unclear": "0", "no answer": "0", "missed": "1"}
    assert row(out, "opus")["declined"] == "1" and row(out, "opus")["fixed"] == "0"
    assert row(out, "sonnet")["fixed"] == "1" and row(out, "sonnet")["missed"] == "1"
    names = {line[10:34].strip() for line in out.splitlines()}
    assert {"opus only", "sonnet only", "Blocking", "Non-blocking", "correctness", "performance"} <= names and "both reviewers" not in names
    declined = out[out.index("## Declined blockers: 1"):out.index("## Other declined")]
    assert "#discussion_r1 " in declined and "Not a bug: nobody calls it." in declined


def test_a_comment_no_answer_reached_and_one_no_rule_can_read(reviewed):
    github(reviewed, thread(1, reviewed.mine[0]), thread(2, reviewed.mine[1], "See the other thread."))
    out = reviewed.call("score")
    assert row(out, "all")["no answer"] == "1" and row(out, "all")["unclear"] == "1"
    assert "See the other thread." in out[out.index("## Answers that no rule could read: 1"):]


def test_a_review_older_than_the_window_is_left_out(reviewed):
    github(reviewed, thread(1, reviewed.mine[0], "Fixed."))
    old = reviewed.run.rename(reviewed.run.with_name("shop-pr7-20200101-000000"))
    assert "posted in 30 days" in reviewed.call("score") and "comments posted in 30 days" in reviewed.call("score")
    assert "of the 0 comments" in reviewed.call("score") and old.exists()
    assert "of the 1 comments" in reviewed.call("score", "--days", "9999")


def test_the_author_may_answer_a_review_of_their_own_pr(reviewed):
    github(reviewed, thread(1, reviewed.mine[0], "Fixed."), thread(2, reviewed.mine[1], "Fixed.", line=40))
    assert row(reviewed.call("score"), "all")["fixed"] == "2"
    github(reviewed, thread(1, reviewed.mine[0], "Fixed.", by="me"))
    assert row(reviewed.call("score"), "all")["no answer"] == "1"
    pr = json.loads((reviewed.run / "pr.json").read_text())
    (reviewed.run / "pr.json").write_text(json.dumps({**pr, "author": {"login": "me"}}))
    assert row(reviewed.call("score"), "all")["fixed"] == "1"


def test_a_run_of_an_old_version_counts(reviewed):
    """Runs before 0.4 name no PEER, but a CODEX_MODEL, and have no reviewers.json, decisions.json or posted.json."""
    with (reviewed.run / "config.env").open("a") as config:
        config.write("CLAUDE_MODEL=opus\nCLAUDE_EFFORT=medium\nCODEX_MODEL=gpt-old\nCODEX_EFFORT=high\n")
    (reviewed.run / "reviewers.json").unlink()
    (reviewed.run / "round1/opus.json").rename(reviewed.run / "round1/claude.json")
    (reviewed.run / "round1/sonnet.json").rename(reviewed.run / "round1/codex.json")
    (reviewed.run / "decisions.json").unlink()
    posted = json.loads((reviewed.run / "posted.json").read_text())
    (reviewed.run / "posted.json").unlink()
    (reviewed.run / "final.md").write_text(f"Posted: {posted['html_url']}\n")
    github(reviewed, thread(1, reviewed.mine[0], "Fixed."), thread(2, reviewed.mine[1], "Not a bug.", line=40))
    out = reviewed.call("score")
    assert row(out, "gpt-old")["declined"] == "1" and row(out, "opus")["fixed"] == "1"
    assert "claude only" in out and "codex only" in out and "not known" not in out


@pytest.fixture(scope="module")
def score(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HOME", str(tmp_path_factory.mktemp("home")))
        patch.syspath_prepend(str(MODULE / "skills/dual-agent-pr-review/scripts"))
        patch.setattr(sys, "dont_write_bytecode", True)
        yield importlib.import_module("score")


@pytest.mark.parametrize("answer, meaning", [
    ("Fixed in 1234567.", "fixed"), ("Good catch, fixed. Leaving out the rest is by design.", "fixed"), ("Agreed, fixed here.", "fixed"),
    ("Took your wording in bafa1e3b6.", "fixed"), ("Agreed, this is a follow-up.", "agreed"), ("Agreed, a real regression. Not fixed in #5.", "agreed"),
    ("yeah, legit", "agreed"), ("Leaving this for a follow-up.", "agreed"), ("Not changed. The edge is invisible.", "declined"),
    ("Leaving this as is for now.", "declined"), ("The risk of this is small.", "declined"), ("Keeping it, since the wrapper adds a lock.", "declined"),
    ("Not done. No case was added in 1234567.", "declined"), ("No change: these lines were not touched in 1234567.", "declined"), ("#12 merged first.", "unclear"),
])
def test_what_an_answer_means(score, answer, meaning):
    assert score.outcome({"answers": [{"body": answer}]}) == meaning


# ── misses ──
@pytest.mark.parametrize("found, more", [
    (True, {}),
    (False, {"line": 5}),  # a finding stands four lines above it
    (False, {"hunk": "@@ -1,4 +1,5 @@\n+a later commit"}),
    (False, {"at": "2026-01-01T00:00:00Z"}),  # fixed before the review began
    (False, {"answer": "Not a bug."}),
    (False, {"answer": None}),
    (False, {"login": "ann"}),  # the author's own remark
    (True, {"by": "colleague"}),  # who took the PR over
    (False, {"by": "bot"}),  # its writer closes it
    (False, {"by": "other[bot]"}),
])
def test_a_miss_is_code_we_read_that_the_author_confirmed_and_we_did_not_find(reviewed, found, more):
    values = {"answer": "Good catch, fixed.", "login": "bot", "line": 20, **more}
    github(reviewed, thread(4, "<!-- id --> this **leaks**", values.pop("answer"), **values))
    out = reviewed.call("misses")
    assert ("bot: this **leaks**\n  answer: Good catch, fixed." in out) == found
    assert f"{int(found)} comments of others beside the 1 reviews" in out


# ── lessons ──
def test_only_an_approved_lesson_reaches_the_reviewers(world):
    world.found()
    world.call("start", URL)
    assert "earlier reviews of this repository taught" not in (world.run / "round1/opus.prompt.md").read_text()
    path = world.root / "home/.claude/dual-review/lessons/acme/shop.md"
    path.parent.mkdir(parents=True)
    path.write_text("# notes\n- [x] Ask: who closes the file?\n- [ ] Do not raise: missing tests.\n")
    world.call("start", URL, "--force")
    for side in ("opus", "sonnet"):
        prompt = (world.run / f"round1/{side}.prompt.md").read_text()
        assert "- Ask: who closes the file?" in prompt and "missing tests" not in prompt
    out = world.call("lessons", "Acme/Shop")
    assert str(path) in out and out.index("who closes the file") < out.index("wait for the user's approval") < out.index("missing tests")


# ── replay ──
@pytest.fixture
def answered(reviewed):
    """The reviewed PR with its answers, and a claude that writes down what it was asked and costs a dollar."""
    github(reviewed, thread(1, reviewed.mine[0], "Fixed."), thread(2, reviewed.mine[1], "Not a bug.", line=40),
           thread(4, "it leaks", "Good catch, fixed.", login="bot", line=20))
    (reviewed.root / "bin/claude").write_text(CLAUDE.replace("path = Path(", "open(os.environ['GH'] + '/asked', 'a').write(model + prompt)\npath = Path(").replace(
        '"num_turns": 9', '"total_cost_usd": 1.0, "num_turns": 9'))
    reviewed.env.pop("CODEX_BIN", None)  # no Codex here: a replay of Claude must not need it
    reviewed.env["PATH"] = ":".join(folder for folder in reviewed.env["PATH"].split(":") if not (Path(folder) / "codex").exists())
    raw = reviewed.run / "round1/opus.raw.json"
    raw.write_text(json.dumps({**json.loads(raw.read_text()), "total_cost_usd": 0.75, "modelUsage": {"big-1": {"costUSD": 0.75}}}))
    return reviewed


def copy_of(run, name, **pr):
    folder = run.with_name(f"{name}-{run.name[-15:]}")
    shutil.copytree(run, folder)
    (folder / "pr.json").write_text(json.dumps({**json.loads((folder / "pr.json").read_text()), **pr}))


def test_a_replay_says_its_price_and_starts_nothing(answered):
    copy_of(answered.run, "other-pr7", url=URL.replace("/shop/", "/other/"))
    out = answered.call("replay", "opus", "--model", "big-1")
    assert "1 old reviews of acme/shop, once more by opus (big-1/medium). Price: about $0.75, going by 2 old reviews." in out and "Nothing was started" in out
    assert "Price: not known" in answered.call("replay", "opus", "--model", "new-2")
    assert "Price: not known" in answered.call("replay", "opus", "--model", "big-1", "--effort", "max")
    raw = answered.run / "round1/sonnet.raw.json"  # the second reviewer was that model
    raw.write_text(json.dumps({**json.loads(raw.read_text()), "total_cost_usd": 0.25}))
    assert "Price: about $0.25" in answered.call("replay", "opus", "--model", "sonnet", "--effort", "high")
    assert "can be run again" in answered.call("replay", "opus", "--last", "0", rc=1)
    assert not (answered.root / "gh/asked").exists() and not (answered.root / "replays").exists()


def test_a_replay_counts_what_the_new_model_finds_again(answered):
    answered.found([finding("A-1", line=2), finding("A-2", line=21), finding("A-3", line=30)])
    out = answered.call("replay", "opus", "--model", "new-2", "--effort", "low", "--go")
    lines = {line[:34].strip(): line[34:].split() for line in out.splitlines()}
    assert lines["now: opus (new-2/low)"] == ["1", "of", "1", "0", "of", "1", "1", "of", "1", "1"]
    assert lines["then: big-1"] == ["1", "of", "1", "0", "of", "1", "0", "of", "1", "0"]
    assert lines["then: sonnet"] == ["0", "of", "1", "1", "of", "1", "0", "of", "1", "0"]
    assert "It cost $1.00." in out
    folder = next((answered.root / "replays").iterdir())
    assert not {"final.md", "decisions.json", "venn.md", "posted.json"} & {path.name for path in folder.iterdir()}
    assert str(answered.run) not in (folder / "config.env").read_text(), "it leads to the old answers"
    asked = (answered.root / "gh/asked").read_text()
    assert asked.startswith("new-2") and str(folder) in asked and str(answered.run) not in asked
    assert "/replay/" not in answered.git("-C", str(answered.root / "work"), "worktree", "list")


def test_a_replay_with_another_brief(answered):
    answered.found()
    brief = answered.root / "brief.md"
    brief.write_text("Only look at {{PR_URL}} in {{RUN_DIR}}. {{TASK}}")
    answered.call("replay", "opus", "--brief", brief, "--go")
    assert f"Only look at {URL} in {next((answered.root / 'replays').iterdir())}. Do a thorough review." in (answered.root / "gh/asked").read_text()
    (answered.run / "round1/values.json").unlink()
    assert "can be run again" in answered.call("replay", "opus", "--brief", brief, "--go", rc=1)


def test_a_replay_stops_when_another_model_answers_for_codex(answered):
    codex(answered, "sys.exit('ERROR: Your workspace is out of credits.')")
    out = answered.call("replay", "codex", "--go")
    assert "gave no result, so the replay stops here" in out and "now: " not in out


def codex(world, body):
    (world.root / "bin/codex").write_text(f"#!/usr/bin/env python3\nimport json, os, sys\nif sys.argv[1] != 'exec': sys.exit(0)\n{body}")
    (world.root / "bin/codex").chmod(0o755)
    world.env["CODEX_BIN"] = str(world.root / "bin/codex")


def test_codex_read_the_code_of_a_replay(answered):
    """Its log names the folder of every command. In a batch with a failed read, commands that name the run folder do not count."""
    codex(answered, f"""open(sys.argv[sys.argv.index('--output-last-message') + 1], 'w').write({json.dumps(json.dumps({"summary": "s", "findings": [finding("B-1", line=2)]}))})
for name in ('app.txt', 'gone.txt'):
    print(f"exec\\n/bin/zsh -lc 'cat {{name}}' in {{os.getcwd()}}", file=sys.stderr)
print(" succeeded in 0ms:\\none\\n exited 1 in 0ms:\\ncat: gone.txt: No such file or directory\\ntokens used\\n1,200", file=sys.stderr)
""")
    out = answered.call("replay", "codex", "--go")
    assert "now: codex (gpt-6.2-sol/medium)" in out and "gave no result" not in out


def test_a_replay_leaves_out_a_pr_whose_commit_is_gone(answered):
    answered.found()
    copy_of(answered.run, "shop-pr8", headRefOid="0" * 40)
    out = answered.call("replay", "opus", "--go")
    assert "left out, its commit is gone" in out and "now: opus (opus/medium)" in out


def test_a_replay_says_why_it_could_not_start(answered):
    assert "codex CLI not found" in answered.call("replay", "codex", "--go")
    assert "/replay/" not in answered.git("-C", str(answered.root / "work"), "worktree", "list")
