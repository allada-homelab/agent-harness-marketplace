"""The drafts this tool leaves: `finish` replaces one the user did not touch, `drafts` lists the unsent
ones, and `submit` publishes one, in the user's name, so every reason not to has a case here."""

import json
import shutil

import pytest
from test_dual_review_command import URL, blocking, decided, saved  # noqa: F401  (fixtures)

LINK = f"{URL}#pullrequestreview-5"


@pytest.fixture
def left(decided):  # noqa: F811
    """PR 7 with a draft that `finish` left there."""
    decided.call("finish", decided.run)
    return decided


def review_again(world):
    """A second review of the same commit, decided; its comment has other words than the first."""
    old = world.run
    old.rename(old.with_name("shop-pr7-20260101-000000"))
    world.call("start", URL, "--force")
    world.pairs()
    world.call("next", world.run)
    world.decide(**{"CC-1": blocking(comment="This breaks for everyone.")})


def edit(world, change):
    drafts = world.drafts
    change(drafts["7"])
    world.write("gh/drafts.json", drafts)


def other_pr(world, url, **more):
    """Another PR with a run and a draft of its own, as `more` describes it."""
    folder = world.root / f"runs/other-pr{url.rpartition('/')[2]}-20260101-000000"
    shutil.copytree(world.run, folder)
    pr = json.loads((folder / "pr.json").read_text())
    (folder / "pr.json").write_text(json.dumps({**pr, "url": url}))
    number = url.rpartition("/")[2]
    if number != "7":
        world.write(f"gh/pr{number}.json", more)
        world.write("gh/drafts.json", {**world.drafts, number: {**world.drafts["7"], "url": f"{url}#pullrequestreview-9", "databaseId": 9}})
    return folder


# ── finish: the user's old draft ──
def test_a_draft_the_user_did_not_touch_is_replaced(left):
    first = left.drafts["7"]
    review_again(left)
    out = left.call("finish", left.run)
    assert left.calls == ["posted", "deleted", "posted"]
    assert "This breaks for everyone." in left.drafts["7"]["comments"]["nodes"][0]["body"]
    assert "Replacing the user's unsent, unchanged draft of 2026-01-01" in out
    assert left.ledger.endswith("1 comment(s), in place of the user's unsent draft of 2026-01-01, which they had not changed\n")
    kept = json.loads((left.run / "replaced.json").read_text())
    assert kept["body"] == first["body"] and kept["comments"][0]["body"] == first["comments"]["nodes"][0]["body"]


def test_line_ends_are_not_an_edit(left):
    edit(left, lambda draft: draft.update(body=draft["body"].replace("\n", "\r\n") + "\r\n"))
    review_again(left)
    left.call("finish", left.run)
    assert left.calls == ["posted", "deleted", "posted"]


@pytest.mark.parametrize("change", [
    lambda draft: draft.update(body=draft["body"] + "\nAnd thanks."),
    lambda draft: draft["comments"]["nodes"][0].update(body="[AI-Review] softer"),
    lambda draft: draft["comments"].update(nodes=[]),
    lambda draft: draft["comments"]["nodes"].append({"path": "app.txt", "originalLine": 2, "body": "mine"}),
    lambda draft: draft["comments"].update(totalCount=101),
    lambda draft: draft.update(body="all mine", comments={"totalCount": 0, "nodes": []}),
], ids=["body", "comment", "comment removed", "comment added", "more than GitHub shows", "their own"])
def test_a_draft_the_user_wrote_or_edited_stays(left, change):
    edit(left, change)
    before = left.drafts
    review_again(left)
    out = left.call("finish", left.run)
    assert "that they wrote or edited: ask them to send or delete it, then run finish again" in out
    assert left.calls == ["posted"] and left.drafts == before
    assert f"Posted: nothing: the user has an unsent draft on this PR, {LINK}" in left.ledger


@pytest.mark.parametrize("trouble, calls", [("keep", ["posted"]), ("down", ["posted", "deleted"])])
def test_no_text_is_lost_when_github_fails_between_the_two(left, trouble, calls):
    first = left.drafts["7"]["body"]
    review_again(left)
    (left.root / "gh" / trouble).touch()
    assert "HTTP 502" in left.call("finish", left.run, rc=1)
    assert left.calls == calls and left.ledger is None
    assert json.loads((left.run / "replaced.json").read_text())["body"] == first
    assert "for everyone" in (left.run / "review.json").read_text()
    (left.root / "gh" / trouble).unlink()
    left.call("finish", left.run)
    assert left.calls == ["posted", "deleted", "posted"] and "for everyone" in json.dumps(left.drafts)


def test_a_run_may_replace_its_own_draft_even_when_the_first_try_failed(left):
    left.decide(**{"CC-1": blocking(comment="Said better.")})
    (left.root / "gh/keep").touch()
    left.call("finish", left.run, "--post", rc=1)
    (left.root / "gh/keep").unlink()
    left.call("finish", left.run, "--post")
    assert left.calls == ["posted", "deleted", "posted"] and "Said better." in json.dumps(left.drafts)


# ── the line the user answers ──
def test_finish_ends_with_one_line_to_answer(decided):  # noqa: F811
    out = decided.call("finish", decided.run)
    assert out.endswith(f"- {LINK} · t · 1 comment · recommend: changes\n`dual-review submit {URL} approve|comment|changes`\n")


def test_minor_comments_go_with_an_approval(left):
    edit(left, lambda draft: draft.update(body="1 non-blocking.", comments={"totalCount": 1, "nodes": [
        {"path": "app.txt", "originalLine": 1, "body": "**[Non-blocking · correctness]** the Blocking queue is slow"}]}))
    edit(left, lambda draft: draft.update(body=draft["body"] + " /dual-agent-pr-review"))
    assert "1 comment · recommend: approve with comments\n" in left.call("drafts")


def test_an_open_question_asks_for_changes(left):
    edit(left, lambda draft: draft["comments"]["nodes"][0].update(body="[AI-Review] **[Open question]** which?"))
    edit(left, lambda draft: draft.update(body="1 open question. /dual-agent-pr-review"))
    assert "recommend: changes\n" in left.call("drafts")


def test_a_push_during_the_review_is_said_at_once(decided):  # noqa: F811
    decided.push("x\n", "other.txt")
    assert "· t · the author pushed since · 1 comment" in decided.call("finish", decided.run)


# ── drafts ──
def test_the_unsent_drafts_are_listed(left):
    base = "https://example.test/acme/shop/pull/"
    other_pr(left, base + "8", state="MERGED", title="over")
    other_pr(left, base + "9", title="moved", headRefOid="f" * 40)
    other_pr(left, base + "10", title="hand-written")
    other_pr(left, base + "11")
    left.write("gh/pr11.json", None)
    left.write("gh/drafts.json", {**left.drafts, "10": {**left.drafts["10"], "body": "my own words"}, "9": {**left.drafts["9"], "createdAt": "2026-01-02T00:00:00Z"}})
    lines = left.call("drafts").splitlines()
    assert lines[0] == f"GitHub did not give {base}11"
    assert lines[1].startswith(f"- {LINK} · t · ") and lines[1].endswith(" days old · 1 comment · recommend: changes")
    assert f"- {base}9#pullrequestreview-9 · moved · " in lines[2] and "days old · the author pushed since · 1 comment" in lines[2]
    assert f"- {base}8#pullrequestreview-9 · over · " in lines[3] and "days old · merged · 1 comment" in lines[3]
    assert lines[4].startswith("2 unsent on open PRs, 1 on closed or merged ones.") and len(lines) == 5
    assert left.calls == ["posted"]


# ── submit ──
@pytest.mark.parametrize("word, event, state", [("approve", "APPROVE", "APPROVED"), ("comment", "COMMENT", "COMMENTED"), ("changes", "REQUEST_CHANGES", "CHANGES_REQUESTED")])
def test_one_word_sends_one_draft_and_is_recorded(left, word, event, state):
    other_pr(left, "https://example.test/acme/shop/pull/8")
    out = left.call("submit", LINK, word)
    assert left.calls == ["posted", f"sent {event}"] and list(left.drafts) == ["8"]
    assert f"Public on {URL} now, as {event}:\n\n1 blocking. Details are in the inline comments." in out
    assert "\n\napp.txt:1\n[AI-Review] **[Blocking · correctness]** This breaks.\n" in out
    assert json.loads((left.run / "submitted.json").read_text())["state"] == state
    assert left.ledger.splitlines()[-2].startswith("Posted: PENDING review") and left.ledger.splitlines()[-1].startswith(f"Sent: {state} {LINK}, 20")
    assert f"There is no unsent draft on {URL}: it was sent or deleted." in left.call("submit", "7", word, rc=1)


@pytest.mark.parametrize("args", [["7"], ["7", "all"], ["all", "approve"], ["7", "8", "approve"], ["7", "approve", "--force"]])
def test_only_one_pr_and_one_known_word(left, args):
    done = left.call("submit", *args, rc=1 if args[0] == "all" else 2)
    assert left.calls == ["posted"], done


def test_a_number_that_two_repositories_have_needs_the_url(left):
    other_pr(left, "https://example.test/acme/till/pull/7")
    assert "more than one repository has it" in left.call("submit", "7", "approve", rc=1)
    left.call("submit", URL, "approve")
    assert left.calls == ["posted", "sent APPROVE"]


@pytest.mark.parametrize("state", ["MERGED", "CLOSED"])
def test_nothing_is_sent_to_a_pr_that_is_over(left, state):
    left.pull(state=state)
    out = left.call("submit", "7", "approve", rc=1)
    assert f"Nothing was sent: the PR is {state.lower()}." in out and f"on GitHub, {LINK}" in out
    assert left.calls == ["posted"]


def test_nothing_is_sent_after_a_push(left):
    left.push("x\n", "other.txt")
    out = left.call("submit", "7", "approve", rc=1)
    assert "Nothing was sent: the author pushed since the review" in out and f"`dual-review start {URL}` reviews the new commit" in out
    assert left.calls == ["posted"]


def test_a_push_before_the_draft_was_left_counts_too(decided):  # noqa: F811
    """After a force-push the draft sits on the new commit, which nobody reviewed."""
    decided.git("-C", str(decided.root / "origin"), "commit", "-q", "--amend", "-m", "other words")
    decided.push("x\n", "other.txt")
    decided.call("finish", decided.run)
    assert decided.drafts["7"]["commit"]["oid"] == json.loads((decided.root / "gh/pr.json").read_text())["headRefOid"]
    assert "the author pushed since the review" in decided.call("submit", "7", "approve", rc=1)
    assert decided.calls == ["posted"]


def test_a_mere_rebase_does_not_stand_in_the_way(left):
    origin = str(left.root / "origin")
    left.git("-C", origin, "checkout", "-q", "main")
    left.commit("x\n", "elsewhere.txt")
    left.git("-C", origin, "checkout", "-q", "feature")
    left.git("-C", origin, "rebase", "-q", "main")
    head = left.git("-C", origin, "rev-parse", "HEAD")
    left.git("-C", origin, "update-ref", "refs/pull/7/head", head)
    left.pull(headRefOid=head)
    left.call("submit", "7", "approve")
    assert left.calls == ["posted", "sent APPROVE"]


def test_a_draft_that_is_the_users_own_is_theirs_to_send(left):
    edit(left, lambda draft: draft.update(body="all mine"))
    assert "is the user's own, not this tool's" in left.call("submit", "7", "approve", rc=1)
    assert left.calls == ["posted"]


def test_another_result_than_asked_for_is_an_alarm(left):
    assert "ERROR: GitHub reports the review as COMMENTED, not APPROVED" in left.call("submit", "7", "approve", rc=1, GH_STATE="COMMENTED")


def test_a_run_without_a_ledger_stays_unfinished(left):
    (left.run / "final.md").unlink()
    left.call("submit", "7", "approve")
    assert left.ledger is None and (left.run / "submitted.json").exists()


def test_a_pr_nobody_reviewed_here_is_refused(left):
    assert "no review of it here" in left.call("submit", "70", "approve", rc=1)
