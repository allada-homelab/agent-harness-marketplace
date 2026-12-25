"""scripts/yes.py: every way an answer, the list it answers and GitHub's present state can disagree.

The list is written to its file by hand, and GitHub's present state is what the test says; all else is real."""
import json
from itertools import pairwise
from types import SimpleNamespace

import pytest

HELLO, NOTES = "octocat/hello", "octocat/notes"
DEPLOYS = """version = 1
[repo."octocat/hello"]
deploys = { "hello.py" = "the public blog" }
"""


def url(number, repo=HELLO):
    return f"https://github.com/{repo}/pull/{number}"


def commit(oid, title="More", by="hubot"):
    return {"commit": {"oid": oid, "committedDate": "2026-12-24T12:00:00Z", "messageHeadline": title,
                       "author": {"name": by}, "parents": {"totalCount": 2 if title.startswith("Merge") else 1}}}


def check(status="COMPLETED", conclusion="SUCCESS"):
    """The `commits` of a PR whose one check, `test`, stands so."""
    one = {"__typename": "CheckRun", "name": "test", "status": status, "conclusion": conclusion,
           "startedAt": "2026-12-24T10:01:00Z", "detailsUrl": "", "checkSuite": {"workflowRun": None}}
    contexts = {"pageInfo": {"hasNextPage": False}, "nodes": [one]}
    return {"nodes": [{"commit": {"statusCheckRollup": {"contexts": contexts}}}]}


RED = {"commits": check(conclusion="FAILURE")}


@pytest.fixture
def desk(load, world, monkeypatch, pr):
    """`put(section, pr, …)`: one more row on the list, as those PRs are now. `push(pr, …)`: commits that came after it,
    `rewrite(pr, text)`: a new text of the PR. `say("1-3", deploy=["2"])`: the answer, whose text is `d.text`. The repos
    take merge commits until `no_merge_commits()`."""
    d = SimpleNamespace(pr=pr, state=world.state, settings=world.settings, github={}, rows=[], reads=[],
                        refused=load("ship").Fail)

    def reread(urls):
        d.reads.append(list(urls))
        return {u: d.github[u] for u in urls if u in d.github}

    monkeypatch.setattr(load("my_prs"), "reread", reread)

    def put(section, *prs, **over):
        saved = []
        for p in prs:
            d.github[p["url"]] = p
            entry = {"url": p["url"], "ref": p["ref"], "sha": p["headRefOid"], "deploys": [], "base": p["baseRefName"],
                     "brings": [], "draft": p["isDraft"], "approval": p["approval"], "at_work": "", "aside": "",
                     "no_review": False, "asks": p["asks"], "holds": p["holds"], "then": p["then"],
                     "ok": section == "merge"}
            saved.append({**entry, **over})
        d.rows.append({"n": len(d.rows) + 1, "section": section, "prs": saved})
        return prs[0]

    def push(p, *commits):
        p["history"]["nodes"] += commits
        p["shas"] += [c["commit"]["oid"] for c in commits]
        p["headRefOid"] = p["shas"][-1]

    def rewrite(p, body):
        p.update(body=body, **load("lines").read(body, p["repo"]))

    def say(*what, but=(), deploy=(), said="merge them", session="here", **more):
        (d.state / "lists").mkdir(parents=True, exist_ok=True)
        (d.state / f"lists/{session}.json").write_text(json.dumps(d.rows))
        yes = load("yes")
        answer = yes.read(list(what), list(but), list(deploy), said, world.now, **more)
        d.text = yes.text(answer)
        return answer

    def no_merge_commits():
        for p in d.github.values():
            p["baseRepository"]["mergeCommitAllowed"] = False

    d.put, d.push, d.rewrite, d.say, d.no_merge_commits = put, push, rewrite, say, no_merge_commits
    d.noted = lambda: [json.loads(line) for line in (d.state / "yes.jsonl").read_text().splitlines()]
    return d


def lands(answer):
    return [land.ref for land in answer.lands]


def three(desk):
    """hello#7, hello#8 and notes#3, in rows 1 to 3."""
    return [desk.put("merge", desk.pr(7)), desk.put("merge", desk.pr(8)), desk.put("merge", desk.pr(3, NOTES))]


def nothing_happened(desk):
    return not desk.reads and not (desk.state / "yes.jsonl").exists()


# --- what the words name ---

@pytest.mark.parametrize("what, expected", [
    (["2"], ["hello#8"]),
    (["1-3"], ["hello#7", "hello#8", "notes#3"]),
    (["3", "1"], ["hello#7", "notes#3"]),
    (["1-2", "hello#7", "1"], ["hello#7", "hello#8"]),
    (["hello#8"], ["hello#8"]),
    (["Octocat/Hello#8"], ["hello#8"]),
    (["https://github.com/octocat/notes/pull/3"], ["notes#3"]),
    (["https://github.com/octocat/notes/pull/3/files#diff-1"], ["notes#3"]),
    (["green"], ["hello#7", "hello#8", "notes#3"]),
])
def test_a_word_names_pull_requests_of_the_list(desk, what, expected):
    three(desk)
    assert lands(desk.say(*what)) == expected


def test_a_row_names_all_its_pull_requests_and_one_can_be_taken_out(desk):
    desk.put("merge", desk.pr(7), desk.pr(3, NOTES))
    assert lands(desk.say("1")) == ["hello#7", "notes#3"]
    assert lands(desk.say("1", but=["notes#3"])) == ["hello#7"]


@pytest.mark.parametrize("word, sentence", [
    ("4", "4 is not on the list"),
    ("0", "0 is not on the list"),
    ("2-4", "2-4 is not on the list"),
    ("3-1", "3-1 is not on the list"),
    ("#7", "#7 alone could be in any repo"),
    ("hello#9", "hello#9 is not on the list"),
    ("https://github.com/octocat/other/pull/7", "is not on the list"),
    ("1,2", "can't read '1,2'"),
    ("all", "can't read 'all'"),
    ("https://example.com/octocat/hello/pull/7", "can't read"),
])
@pytest.mark.parametrize("place", ["what", "but", "deploy"])
def test_one_word_that_names_nothing_stops_the_whole_answer(desk, word, sentence, place):
    three(desk)
    given = {"what": ["1"], "but": [], "deploy": []}
    given[place] = [*given[place], word]
    with pytest.raises(desk.refused) as e:
        desk.say(*given["what"], but=given["but"], deploy=given["deploy"])
    assert sentence in str(e.value)
    assert nothing_happened(desk)


@pytest.mark.parametrize("word", ["2", "1-3"])
def test_a_number_whose_row_asks_for_no_merge_is_refused_with_what_it_asks(desk, word):
    desk.put("merge", desk.pr(7))
    desk.rows.append({"n": 2, "section": "read it and approve", "prs": []})
    desk.put("merge", desk.pr(8))
    with pytest.raises(desk.refused, match='row 2 asks for no merge but says "read it and approve"'):
        desk.say(word)
    assert nothing_happened(desk)
    assert lands(desk.say("1", "3")) == ["hello#7", "hello#8"]


@pytest.mark.parametrize("given", ["answered", "then"])
def test_so_is_one_whose_question_or_step_they_agreed_to(desk, given):
    desk.put("merge", desk.pr(7))
    desk.rows.append({"n": 2, "section": "read it and approve", "prs": []})
    with pytest.raises(desk.refused, match="row 2 asks for no merge"):
        desk.say("1", **{given: ["2"]})


def test_but_not_a_row_that_asks_for_no_merge_leaves_the_others(desk):
    desk.put("merge", desk.pr(7))
    desk.rows.append({"n": 2, "section": "read it and approve", "prs": []})
    assert lands(desk.say("green", but=["2"])) == ["hello#7"]


def test_a_name_is_the_whole_name_of_a_repo(desk):
    desk.put("merge", desk.pr(7, "octocat/othello"))
    desk.put("merge", desk.pr(7))
    assert lands(desk.say("hello#7")) == ["hello#7"]


def test_a_name_that_two_repos_share_is_asked_about(desk):
    desk.put("merge", desk.pr(7, ref="octocat/hello#7"))
    desk.put("merge", desk.pr(7, "example/hello", ref="example/hello#7"))
    with pytest.raises(desk.refused, match="hello#7 could be octocat/hello#7 or example/hello#7"):
        desk.say("hello#7")
    assert lands(desk.say("example/hello#7")) == ["example/hello#7"]


@pytest.mark.parametrize("session", ["another", ""])
def test_only_a_list_of_this_session_can_be_answered(desk, session):
    three(desk)
    with pytest.raises(desk.refused, match="No list was shown in this session. Run: software-factory list"):
        desk.say("1", session=session)
    assert nothing_happened(desk)


def test_a_yes_without_the_users_words_is_none(desk):
    three(desk)
    with pytest.raises(desk.refused, match="own words"):
        desk.say("1", said="  ")
    assert nothing_happened(desk)


def test_a_deploy_agreed_for_one_that_is_not_to_land_is_a_misread_answer(desk):
    three(desk)
    with pytest.raises(desk.refused, match="notes#3 is named for its deploy, but not to land"):
        desk.say("1", deploy=["3"])
    assert nothing_happened(desk)
    assert lands(desk.say("1-3", but=["3"], deploy=["1-3"])) == ["hello#7", "hello#8"]


# --- "the green ones" ---

def test_the_green_ones_leave_out_what_the_list_did_not_call_green_and_say_why(desk):
    desk.put("merge", desk.pr(1))
    desk.put("merge", desk.pr(2), ok=False, no_review=True)
    desk.put("merge", desk.pr(3), ok=False, at_work='session "k3s upgrade" is on it')
    desk.put("merge", desk.pr(4), ok=False, brings=["hello#1", "hello#99"])
    desk.put("merge", desk.pr(5), ok=False)
    desk.put("merge", desk.pr(7), ok=False, aside="on hold")
    desk.put("drafts", desk.pr(6, isDraft=True))
    desk.put("fix", desk.pr(8))
    desk.github[url(99)] = desk.pr(99)
    assert lands(desk.say("green")) == ["hello#1"]
    assert ('Left out of "the green ones": hello#2 (no review); hello#3 (session "k3s upgrade" is on it); '
            "hello#4 (brings hello#99); hello#5 (your settings have a mistake about its repo); hello#7 (on hold); "
            "hello#6 (a draft)"
            ) in desk.text
    assert "hello#8" not in desk.text


def test_a_green_one_that_a_session_took_up_since_the_list_is_left_out_but_lands_when_named(desk):
    three(desk)
    desk.github[url(8)]["pushed"] = "2026-12-24T15:42:00Z"
    assert lands(desk.say("green")) == ["hello#7", "notes#3"]
    assert 'Left out of "the green ones": hello#8 (pushed 1 minute ago)' in desk.text
    assert lands(desk.say("green", "2")) == ["hello#7", "hello#8", "notes#3"]
    assert "Left out" not in desk.text


def test_a_green_one_that_a_worker_has_claimed_since_the_list_is_left_out_but_lands_when_named(desk, load, monkeypatch):
    three(desk)
    claim = {"purpose": "factory: 5 finish · hello", "holder": "hello-1", "alive": True}
    monkeypatch.setattr(load("tools"), "claims", lambda now: {"pr:hello#8": claim})
    assert lands(desk.say("green")) == ["hello#7", "notes#3"]
    assert 'Left out of "the green ones": hello#8 (session "hello-1" is on it)' in desk.text
    assert lands(desk.say("2")) == ["hello#8"]
    assert '(hello#8: session "hello-1" is on it; you named it all the same)' in desk.text


@pytest.fixture
def aside(desk, load, world):
    """Since the list, hello#7 is paused and hello#8 on hold; so is EX-1 paused, which notes#3 belongs to. Gives what
    is paused still."""
    items, store = load("items"), load("store")
    three(desk)[2]["body"] = "Part of EX-1"
    desk.settings('version = 1\n[on]\nparts = ["linear"]\n')
    store.save(store.ITEMS(), {**items.BEFORE, "tickets": {"EX-1": {"part": "linear"}}})
    store.USER().write_text("## Focus order\n\n- hello#8 the export [hold]\n")
    pause = {"until": world.now + 2 * 86400, "note": "", "set": 1}
    store.save(store.PAUSES(), {"octocat/hello#7": pause, "EX-1": pause})
    return lambda: [*store.load(store.PAUSES())]


def test_what_the_user_put_aside_is_none_of_the_green_ones(desk, aside):
    assert lands(desk.say("green")) == []
    assert ('Left out of "the green ones": hello#7 (paused until 12-26); hello#8 (on hold); '
            "notes#3 (EX-1 is paused until 12-26)") in desk.text
    assert aside() == ["octocat/hello#7", "EX-1"]


def test_what_the_user_put_aside_lands_when_named_and_its_own_pause_ends(desk, aside):
    assert lands(desk.say("1-3")) == ["hello#7", "hello#8", "notes#3"]
    assert "    (hello#7: its pause ends)\n    (hello#8: it was on hold)\n" in desk.text
    assert "    (notes#3: EX-1 stays paused)\n" in desk.text
    assert aside() == ["EX-1"]


def test_a_line_of_user_md_with_a_mistake_holds_its_pull_request_and_is_the_reason(desk, load):
    three(desk)
    desk.state.mkdir(exist_ok=True)
    load("store").USER().write_text("## Focus order\n\n- hello#8 the export [due Friday]\n")
    assert lands(desk.say("green")) == ["hello#7", "notes#3"]
    assert "Left out of \"the green ones\": hello#8 (its line in user.md can't be read)" in desk.text


def test_a_pause_stays_while_its_pull_request_asks_something_first(desk, aside):
    desk.github[url(7)]["marker"] = "the public blog"
    assert lands(desk.say("1")) == [] and "pause" not in desk.text
    assert aside() == ["octocat/hello#7", "EX-1"]


def test_what_the_user_took_out_is_not_told_as_left_out(desk):
    three(desk)
    desk.github[url(8)]["pushed"] = "2026-12-24T15:42:00Z"
    assert lands(desk.say("green", but=["2"])) == ["hello#7", "notes#3"]
    assert "Left out" not in desk.text


# --- GitHub moved on since the list ---

@pytest.mark.parametrize("state, sentence", [("MERGED", "it was merged meanwhile"),
                                             ("CLOSED", "it was closed meanwhile")])
def test_what_is_over_does_not_land(desk, state, sentence):
    p = three(desk)[0]
    p["state"] = state
    assert lands(desk.say("1-2")) == ["hello#8"]
    assert f"Can't land now:\n  hello#7  {sentence}" in desk.text


def test_one_that_github_no_longer_shows_does_not_stop_the_others(desk):
    three(desk)
    del desk.github[url(3, NOTES)]
    assert lands(desk.say("1-3")) == ["hello#7", "hello#8"]
    assert "notes#3  GitHub no longer shows it" in desk.text


@pytest.mark.parametrize("now, sentence", [
    (RED, "red: test"),
    ({"commits": check("IN_PROGRESS", None)}, "still running: test"),
    ({"mergeable": "CONFLICTING"}, "conflicts with main"),
    ({"reviewDecision": "REVIEW_REQUIRED"}, "waits for a review"),
    ({"reviewThreads": {"nodes": [{"isResolved": False, "isOutdated": False, "comments": {"nodes": [
        {"author": {"login": "mona"}, "body": "Why?", "url": "https://example.com/1"}]}}]}}, "answer 1 review comment: "),
])
def test_what_lacks_something_now_does_not_land_and_says_what(desk, now, sentence):
    three(desk)[0].update(now)
    assert lands(desk.say("1-2")) == ["hello#8"]
    assert f"Can't land now:\n  hello#7  {sentence}" in desk.text


def test_a_check_that_the_settings_demand_and_nobody_ran_holds_it(desk):
    three(desk)
    desk.settings('version = 1\n[repo."octocat/hello"]\nmust_run = ["build"]\n')
    assert lands(desk.say("1-3")) == ["notes#3"]


def test_a_step_that_is_owed_before_the_merge_holds_it(desk):
    three(desk)
    desk.settings('version = 1\n[repo."octocat/hello"]\n'
                  'before_merge = { when = "test", unless = "apply", say = "apply, then merge" }\n')
    assert lands(desk.say("1")) == []
    assert "hello#7  approved and green: apply, then merge" in desk.text


def test_a_named_draft_lands_when_only_leaving_draft_is_left(desk):
    desk.put("drafts", desk.pr(7, isDraft=True))
    assert lands(desk.say("1")) == ["hello#7"]


@pytest.mark.parametrize("over, sentence", [(RED, "red: test"),
                                            ({"reviewDecision": "REVIEW_REQUIRED"}, "waits for a review")])
def test_a_named_draft_that_lacks_more_than_leaving_draft_does_not_land(desk, over, sentence):
    desk.put("drafts", desk.pr(7, isDraft=True, **over))
    assert lands(desk.say("1")) == []
    assert f"hello#7  {sentence}" in desk.text


def test_one_that_was_made_a_draft_after_the_list_is_asked_about(desk):
    three(desk)[0]["isDraft"] = True
    assert lands(desk.say("1-2")) == ["hello#8"]
    assert "Asks you first:\n  hello#7  it was made a draft again after you saw it" in desk.text


@pytest.mark.parametrize("what", ["1", "1-3", "green", "hello#7"])
def test_new_commits_are_asked_about_however_it_was_named(desk, what):
    p = three(desk)[0]
    seen = p["headRefOid"]
    desk.push(p, commit("b1" * 20), commit("b2" * 20))
    assert "hello#7" not in lands(desk.say(what))
    assert ("Asks you first:\n  hello#7  changed since you saw it: 2 commits by hubot. See "
            f"https://github.com/octocat/hello/compare/{seen}...{'b2' * 20}") in desk.text


def test_the_commits_are_counted_without_merges_of_the_default_branch_and_each_author_is_named_once(desk):
    p = three(desk)[0]
    desk.push(p, commit("b1" * 20, by="mona"), commit("b2" * 20, "Merge branch 'main' into feat/7"), commit("b3" * 20))
    desk.say("1")
    assert "changed since you saw it: 2 commits by mona and hubot." in desk.text
    p["history"]["nodes"][1:] = [commit("b3" * 20)]
    desk.say("1")
    assert "changed since you saw it: 1 commit by hubot." in desk.text


@pytest.mark.parametrize("title", [
    "Merge branch 'main'",
    "Merge branch 'main' into feat/7",
    "Merge remote-tracking branch 'origin/main' into feat/7",
    "Merge branch 'main' of github.com:octocat/hello into feat/7",
    "Merge branch 'main' into feat/a-long-name-that-GitHub-cu…",
])
def test_a_merge_of_the_default_branch_is_no_change_and_the_note_still_names_the_commit_that_was_seen(desk, title):
    p = three(desk)[0]
    seen = p["headRefOid"]
    desk.push(p, commit("b1" * 20, title))
    assert lands(desk.say("1")) == ["hello#7"]
    assert desk.noted()[-1]["lands"] == [{"url": url(7), "sha": seen, "after": [], "holds": [], "then": []}]


@pytest.mark.parametrize("title", [
    "Merge branch 'next' into feat/7",
    "Merge branch 'main' and rewrite the tests",
    "Merge branches 'main' and 'next' into feat/7",
    "Merge branch 'main' of github.com:mona/hello into feat/7",
    "Merge remote-tracking branch 'mona/main' into feat/7",
    "Revert \"Merge branch 'main' into feat/7\"",
    "Merge pull request #9 from mona/main",
])
def test_a_merge_of_anything_else_is_a_change(desk, title):
    desk.push(three(desk)[0], commit("b1" * 20, title))
    assert lands(desk.say("1")) == []
    assert "hello#7  changed since you saw it: 1 commit by hubot." in desk.text


def test_replaced_commits_are_a_change(desk):
    p = three(desk)[0]
    p["history"]["nodes"], p["shas"], p["last_author"] = [], [], "mona"
    desk.push(p, commit("b1" * 20, "Merge branch 'main' into feat/7"))
    assert lands(desk.say("1")) == []
    assert "hello#7  changed since you saw it: its commits were replaced, the last one is by mona. See " in desk.text


def test_a_head_that_the_commits_do_not_explain_is_a_change(desk):
    three(desk)[0]["headRefOid"] = "b1" * 20
    assert lands(desk.say("1")) == []
    assert "hello#7  changed since you saw it" in desk.text


# --- deploys ---

@pytest.mark.parametrize("what", [["1-3"], ["green"], ["hello#7", "hello#8", "notes#3"]])
def test_a_deploy_is_asked_about_however_the_pull_request_was_named(desk, what):
    three(desk)
    desk.settings(DEPLOYS)
    assert lands(desk.say(*what)) == ["notes#3"]
    assert ('Asks you first:\n  hello#7  its merge deploys: the public blog. Say "deploy hello#7"\n'
            '  hello#8  its merge deploys: the public blog. Say "deploy hello#8"') in desk.text


@pytest.mark.parametrize("deploy, expected", [("2", ["hello#8", "notes#3"]),
                                              ("1-2", ["hello#7", "hello#8", "notes#3"])])
def test_only_the_deploys_that_were_named_go(desk, deploy, expected):
    three(desk)
    desk.settings(DEPLOYS)
    assert lands(desk.say("1-3", deploy=[deploy])) == expected


def test_a_repo_that_says_only_now_that_a_merge_deploys_is_asked_about(desk):
    three(desk)[0]["marker"] = "the shop"
    assert lands(desk.say("1-2")) == ["hello#8"]
    assert "its merge deploys: the shop" in desk.text


def test_files_that_could_not_be_read_count_as_a_deploy(desk):
    three(desk)[0]["paths"] = None
    desk.settings(DEPLOYS.replace("hello.py", "site/"))
    assert lands(desk.say("2")) == ["hello#8"]
    assert lands(desk.say("1-2")) == ["hello#8"]


def test_in_a_row_of_several_the_deploy_is_asked_for_by_name(desk):
    desk.put("merge", desk.pr(7), desk.pr(3, NOTES, marker="the notes"))
    desk.say("1")
    assert 'notes#3  its merge deploys: the notes. Say "deploy notes#3"' in desk.text


def test_all_that_is_asked_about_one_is_asked_at_once(desk):
    p = three(desk)[0]
    desk.push(p, commit("b1" * 20))
    desk.settings(DEPLOYS)
    desk.say("1")
    assert "hello#7  changed since" in desk.text and "hello#7  its merge deploys" in desk.text


# --- a question in its text ---

FRENCH = "Asks: in French too?"


def asking(desk):
    """hello#7, whose text asks something, in row 1, and hello#8 in row 2."""
    return desk.put("you", desk.pr(7, body=FRENCH)), desk.put("merge", desk.pr(8))


@pytest.mark.parametrize("what", [["1", "2"], ["1-2"], ["hello#7", "green"]])
def test_a_question_comes_back_however_the_pull_request_was_named(desk, what):
    asking(desk)
    assert lands(desk.say(*what)) == ["hello#8"]
    assert 'Asks you first:\n  hello#7  asks you: "in French too?"\n' in desk.text


def test_the_green_ones_leave_out_one_that_asks_and_say_so(desk):
    asking(desk)
    assert lands(desk.say("green")) == ["hello#8"]
    assert 'Left out of "the green ones": hello#7 (asks you: "in French too?")' in desk.text


def test_it_lands_once_they_have_answered(desk):
    asking(desk)
    assert lands(desk.say("1-2", answered=["1"])) == ["hello#7", "hello#8"]
    assert desk.text.startswith("Understood: land hello#7, hello#8; answered hello#7. ")
    assert [one["holds"] for one in desk.noted()[-1]["lands"]] == [[FRENCH], []]


@pytest.mark.parametrize("late", [f"{FRENCH}\nAsks: and drop the old table?", "Asks: and drop the old table?"])
def test_an_answer_covers_only_questions_that_the_list_showed(desk, late):
    seven, eight = asking(desk)
    desk.rewrite(seven, late)
    desk.rewrite(eight, "Asks: and drop the old table?")
    assert lands(desk.say("1-2", answered=["1-2"])) == []
    assert ('hello#7, hello#8  its text says since you saw it: "Asks: and drop the old table?" '
            "(to land it as it is now, name it on a new list)") in desk.text


def test_a_question_that_was_ticked_off_since_the_list_is_none(desk):
    desk.rewrite(asking(desk)[0], f"- [x] {FRENCH}")
    assert lands(desk.say("1-2")) == ["hello#7", "hello#8"]


def test_an_answer_for_one_that_is_not_to_land_is_a_misread_answer(desk):
    asking(desk)
    with pytest.raises(desk.refused, match="hello#7 is named for its question, but not to land"):
        desk.say("2", answered=["1"])


def test_an_answer_covers_nothing_but_the_question(desk):
    asking(desk)
    desk.settings(DEPLOYS)
    assert lands(desk.say("1", answered=["1"])) == []
    assert "hello#7  its merge deploys: the public blog" in desk.text


def test_a_question_in_a_draft_is_asked_when_the_draft_is_named(desk):
    desk.put("drafts", desk.pr(7, isDraft=True, body=FRENCH))
    assert lands(desk.say("1")) == []
    assert lands(desk.say("1", answered=["1"])) == ["hello#7"]


# --- a step after its merge ---

SEED = "Then: make seed"


@pytest.mark.parametrize("what, then, agreed, told", [
    (["1-3"], [], [], "still to do"), (["green"], ["1"], ["make seed"], "they agreed to it"),
    (["1-3"], ["1-3"], ["make seed"], "they agreed to it")])
def test_a_step_after_the_merge_stops_nothing_and_is_agreed_to_by_name(desk, what, then, agreed, told):
    desk.rewrite(desk.pr(7), "")
    desk.put("merge", desk.pr(7, body=SEED))
    desk.put("merge", desk.pr(8))
    desk.put("merge", desk.pr(3, NOTES))
    assert lands(desk.say(*what, then=then)) == ["hello#7", "hello#8", "notes#3"]
    assert f"    (hello#7: after its merge `make seed`, {told})\n" in desk.text
    assert [one["then"] for one in desk.noted()[-1]["lands"]] == [agreed, [], []]


def test_an_answer_covers_the_steps_of_all_that_it_names_in_a_stack(desk):
    lower = desk.put("merge", desk.pr(7, body=SEED))
    desk.put("merge", desk.pr(8, baseRefName=lower["headRefName"], onto="hello#7", body="Then: tell mona"))
    assert lands(desk.say("1-2", then=["1"])) == ["hello#7", "hello#8"]
    assert [one["then"] for one in desk.noted()[-1]["lands"]] == [["make seed"], []]


def test_a_step_that_was_written_or_changed_after_the_list_is_not_agreed_to(desk):
    seven = desk.put("merge", desk.pr(7, body=SEED))
    desk.rewrite(seven, "Then: make seed && make clean")
    assert lands(desk.say("1", then=["1"])) == ["hello#7"]
    assert "(hello#7: after its merge `make seed && make clean`, still to do)" in desk.text
    assert desk.noted()[-1]["lands"][0]["then"] == []


def test_a_step_of_one_that_is_not_to_land_is_a_misread_answer(desk):
    three(desk)
    with pytest.raises(desk.refused, match="hello#8 is named for its step after the merge, but not to land"):
        desk.say("1", then=["2"])


@pytest.mark.parametrize("what", ["2", "hello#4"])
def test_what_is_still_to_do_after_a_merge_does_not_land(desk, what):
    desk.put("merge", desk.pr(7))
    desk.rows.append({"n": 2, "section": "owed", "prs": [{"url": url(4), "ref": "hello#4", "step": "make seed"}]})
    with pytest.raises(desk.refused, match="hello#4 is merged already. Once its step is done: software-factory done 2"):
        desk.say(what)


# --- one that its text puts after another ---

def after(desk, upper, *lower):
    """The text of `upper` says that it lands after these."""
    body = "\n".join(f"After: {p['url']}" for p in lower)
    desk.rewrite(upper, body)
    upper["after"] = [{"url": p["url"], "ref": p["ref"], "live": False} for p in lower if p["state"] == "OPEN"]
    for row in desk.rows:
        for shown in row["prs"]:
            if shown["url"] == upper["url"]:
                shown["holds"] = upper["holds"]


@pytest.mark.parametrize("what", [["1-3"], ["green"], ["1", "3"]])
def test_one_lands_after_the_one_its_text_names_also_of_another_repo(desk, what):
    upper, _, lower = three(desk)
    after(desk, upper, lower)
    answer = desk.say(*what)
    assert answer.lands[-1][:4] == (url(7), "hello#7", HELLO, upper["headRefOid"])
    assert answer.lands[-1].after == (url(3, NOTES),)
    assert "hello#7 once notes#3 has landed" in desk.text


def test_one_that_lands_after_another_is_no_part_of_an_answer_without_that_one(desk):
    upper, _, lower = three(desk)
    after(desk, upper, lower)
    assert lands(desk.say("1-2")) == ["hello#8"]
    assert "Asks you first:\n  hello#7  it can land only after notes#3: name both\n" in desk.text


def test_one_that_lands_after_a_pull_request_that_is_not_on_the_list_links_it(desk):
    after(desk, three(desk)[0], desk.pr(9, "mona/app"))
    assert lands(desk.say("1-3")) == ["hello#8", "notes#3"]
    assert f"hello#7  it can land only after app#9, which is not on this list: {url(9, 'mona/app')}\n" in desk.text


def test_one_does_not_land_when_the_one_before_it_can_not(desk):
    upper, _, lower = three(desk)
    after(desk, upper, lower)
    lower.update(RED)
    assert lands(desk.say("1-3")) == ["hello#8"]
    assert "hello#7  it can land only after notes#3, which can't land now" in desk.text


def test_two_that_wait_for_each_other_are_asked_about(desk):
    first, _, third = three(desk)
    after(desk, first, third)
    after(desk, third, first)
    assert lands(desk.say("1-3")) == ["hello#8"]
    assert "hello#7  it can land only after notes#3, which waits for it in turn: mend one of the texts" in desk.text
    assert "notes#3  it can land only after hello#7, which asks you something first" in desk.text


def test_one_that_has_to_run_first_cannot_land_with_the_same_yes(desk):
    upper, _, lower = three(desk)
    after(desk, upper, lower)
    upper["after"][0]["live"] = True
    assert lands(desk.say("1-3", answered=["1"])) == ["hello#8", "notes#3"]
    assert "Can't land now:\n  hello#7  lands once notes#3 runs" in desk.text


def test_a_line_after_that_came_since_the_list_is_asked_about(desk):
    upper, _, lower = three(desk)
    after(desk, upper, lower)
    desk.rows[0]["prs"][0]["holds"] = []
    assert lands(desk.say("1-3")) == ["hello#8", "notes#3"]
    assert f'hello#7  its text says since you saw it: "After: {url(3, NOTES)}"' in desk.text


def test_an_answer_does_not_cover_a_line_that_became_a_question_since_the_list(desk):
    """When the list was shown, hello#3 was open. It was closed since."""
    seven, _ = asking(desk)
    seven["asks"] = [*seven["asks"], "After: #3 (hello#3: closed, not merged)"]
    assert lands(desk.say("1", answered=["1"])) == []
    assert ('hello#7  asks you: "After: #3 (hello#3: closed, not merged)" (to land it as it is now, '
            "name it on a new list)") in desk.text


def test_those_that_land_after_one_of_another_repo_are_not_joined_with_the_others(desk):
    upper, _, lower = three(desk)
    desk.put("merge", desk.pr(9))
    after(desk, upper, lower)
    desk.say("1-4")
    assert ("  octocat/hello: hello#8 and hello#9 joined, checked once, then hello#7 once notes#3 has landed\n"
            in desk.text)


# --- pull requests that come along ---

def built_on(desk, upper, lower):
    """`upper` holds the commits of `lower` too."""
    upper["shas"] = [*lower["shas"], *upper["shas"]]
    upper["history"]["nodes"] = [*lower["history"]["nodes"], *upper["history"]["nodes"]]


def chain(desk, count=3):
    """hello#1, hello#2, …, each built on the one before and aimed at the default branch, in rows of the same number."""
    prs = [desk.pr(n) for n in range(1, count + 1)]
    for lower, upper in pairwise(prs):
        built_on(desk, upper, lower)
    for i, p in enumerate(prs):
        desk.put("merge", p, brings=[lower["ref"] for lower in prs[:i]])
    return prs


@pytest.mark.parametrize("what, sentence", [
    (["2"], "hello#2  It brings hello#1. Both?"),
    (["3"], "hello#3  It brings hello#1 and hello#2. All three?"),
    (["4"], "hello#4  It brings hello#1, hello#2 and hello#3. All 4?"),
    (["3", "2"], "hello#3  It brings hello#1. Both?"),
])
def test_one_that_brings_others_along_asks_when_the_yes_does_not_name_them(desk, what, sentence):
    chain(desk, 4)
    assert lands(desk.say(*what)) == []
    assert sentence in desk.text


def test_the_ones_brought_along_go_first_and_the_upper_one_waits_for_them(desk):
    desk.put("fix", desk.pr(9))
    lower, upper = desk.pr(7), desk.pr(8)
    built_on(desk, upper, lower)
    desk.put("merge", upper, brings=["hello#7"])
    desk.put("merge", lower)
    desk.no_merge_commits()
    assert lands(desk.say("2-3")) == ["hello#7", "hello#8"]
    assert "\n  octocat/hello: hello#7, then hello#8 once hello#7 has landed\n" in desk.text
    assert desk.noted()[-1]["lands"] == [
        {"url": url(7), "sha": lower["headRefOid"], "after": [], "holds": [], "then": []},
        {"url": url(8), "sha": upper["headRefOid"], "after": [url(7)], "holds": [], "then": []}]


def test_each_of_a_chain_waits_for_all_below_it(desk):
    chain(desk)
    desk.no_merge_commits()
    assert [land.after for land in desk.say("1-3").lands] == [(), (url(1),), (url(1), url(2))]
    assert "then hello#3 once hello#1 and hello#2 have landed\n" in desk.text


def test_what_builds_on_one_that_is_not_joined_is_not_joined_either(desk):
    lower = chain(desk, 2)[0]
    desk.push(lower, commit("b1" * 20, "Merge branch 'main' into feat/1"))
    desk.put("merge", desk.pr(7))
    desk.put("merge", desk.pr(8))
    desk.say("1-4")
    assert "  octocat/hello: hello#7 and hello#8 joined, checked once, then hello#1, then hello#2 once hello#1 has landed\n" in desk.text


def test_nothing_lands_that_would_bring_along_one_that_cannot_land(desk):
    chain(desk)[0].update(RED)
    assert lands(desk.say("1-3")) == []
    assert "hello#1  red: test" in desk.text
    assert "hello#2, hello#3  it can land only after hello#1, which can't land now" in desk.text


def test_what_builds_on_one_with_a_question_waits_for_the_answer(desk):
    desk.rewrite(chain(desk)[1], FRENCH)
    desk.rows[1]["prs"][0].update(asks=["in French too?"], holds=[FRENCH])
    assert lands(desk.say("1-3")) == ["hello#1"]
    assert "hello#3  it can land only after hello#2, which asks you something first" in desk.text
    assert lands(desk.say("1-3", answered=["2"])) == ["hello#1", "hello#2", "hello#3"]


def test_nothing_lands_that_would_bring_along_one_that_is_asked_about(desk):
    prs = chain(desk)
    desk.push(prs[0], commit("b1" * 20))
    assert lands(desk.say("1-3")) == []
    assert "Asks you first:\n  hello#1  changed since" in desk.text
    assert "hello#2, hello#3  it can land only after hello#1, which asks you something first" in desk.text
    assert "Can't land" not in desk.text


def test_one_brought_along_that_the_user_took_out_is_asked_about(desk):
    chain(desk, 2)
    assert lands(desk.say("1-2", but=["1"])) == []
    assert "It brings hello#1. Both?" in desk.text


def test_a_merged_one_no_longer_comes_along(desk):
    chain(desk, 2)[0]["state"] = "MERGED"
    assert lands(desk.say("2")) == ["hello#2"]


@pytest.mark.parametrize("what", [["2"], ["1-2"]])
def test_the_commits_of_a_closed_one_are_asked_about(desk, what):
    chain(desk, 2)[0]["state"] = "CLOSED"
    assert lands(desk.say(*what)) == []
    assert "hello#2  it holds the commits of hello#1, which was closed without a merge" in desk.text


def test_the_old_commits_of_one_that_was_rewritten_since_still_come_along(desk):
    lower = chain(desk, 2)[0]
    lower["history"]["nodes"], lower["shas"] = [], []
    desk.push(lower, commit("b1" * 20))
    assert lands(desk.say("2")) == []
    assert "It brings hello#1. Both?" in desk.text


def test_one_that_comes_along_only_since_the_list_is_asked_about(desk):
    """hello#8 aimed at hello#7's branch when the list was shown, and aims at the default branch now."""
    lower, upper = desk.pr(7), desk.pr(8)
    built_on(desk, upper, lower)
    desk.put("merge", lower)
    desk.put("merge", upper)
    assert lands(desk.say("2")) == []
    assert "hello#8  It brings hello#7. Both?" in desk.text


def test_one_that_brings_a_pull_request_the_list_did_not_show_links_it(desk):
    desk.put("merge", desk.pr(8), brings=["hello#120"])
    desk.github[url(120)] = desk.pr(120)
    assert lands(desk.say("1")) == []
    assert ("It brings hello#120. Both? (hello#120 is not on this list, it is old or hidden by your settings: "
            f"{url(120)})") in desk.text
    desk.github[url(120)]["state"] = "MERGED"
    assert lands(desk.say("1")) == ["hello#8"]


def test_two_with_the_same_commits_land_one_after_the_other(desk):
    first, second = desk.pr(7), desk.pr(8)
    second.update(headRefOid=first["headRefOid"], shas=list(first["shas"]))
    desk.put("merge", first, brings=["hello#8"])
    desk.put("merge", second, brings=["hello#7"])
    assert sorted(lands(desk.say("1-2"))) == ["hello#7", "hello#8"]
    assert lands(desk.say("1")) == []


def test_the_lower_one_goes_first_also_when_it_took_in_the_default_branch_since(desk):
    """Then each has a commit the other lacks, so that by the commits alone each brings the other."""
    lower, upper = chain(desk, 2)
    desk.push(lower, commit("b1" * 20, "Merge branch 'main' into feat/1"))
    assert [(land.ref, land.after) for land in desk.say("1-2").lands] == [("hello#1", ()), ("hello#2", (url(1),))]


# --- the branch it aims at ---

def stacked(desk):
    """hello#8 in row 1 aims at the branch of hello#7 in row 2."""
    lower = desk.pr(7)
    upper = desk.put("merge", desk.pr(8, baseRefName=lower["headRefName"], onto="hello#7"))
    return upper, desk.put("merge", lower)


def test_a_stacked_one_lands_after_the_one_below_it(desk):
    stacked(desk)
    desk.no_merge_commits()
    assert lands(desk.say("1-2")) == ["hello#7", "hello#8"]
    assert "  octocat/hello: hello#7, then hello#8 once hello#7 has landed\n" in desk.text


def test_a_stacked_one_alone_is_asked_about(desk):
    stacked(desk)
    assert lands(desk.say("1")) == []
    assert "hello#8  it can land only after hello#7: name both" in desk.text


def test_a_stacked_one_does_not_land_in_the_branch_of_one_that_cannot_land(desk):
    stacked(desk)[1].update(RED)
    assert lands(desk.say("1-2")) == []
    assert "hello#8  it can land only after hello#7, which can't land now" in desk.text


def test_one_that_aims_at_any_other_branch_is_asked_about(desk):
    """Also the branch of a pull request that has merged since: what lands there arrives nowhere."""
    upper, lower = stacked(desk)
    upper["onto"], lower["state"] = None, "MERGED"
    assert lands(desk.say("1-2")) == []
    assert 'hello#8  it aims at branch "feat/7", not main' in desk.text


def test_one_stacked_on_a_pull_request_the_list_did_not_show_links_it(desk):
    desk.put("merge", desk.pr(8, baseRefName="feat/99", onto="hello#99"))
    assert lands(desk.say("1")) == []
    assert ("hello#8  it can land only after hello#99, which is not on this list, it is old or hidden by your settings: "
            f"{url(99)}") in desk.text


@pytest.mark.parametrize("was", ["next", "feat/120"])
def test_one_that_aimed_at_another_branch_when_it_was_shown_is_asked_about(desk, was):
    """Aimed at the default branch it lands all that the other branch holds too, and the list did not say so."""
    p = desk.put("merge", desk.pr(8, baseRefName=was))
    p["baseRefName"] = "main"
    assert lands(desk.say("1")) == []
    assert f'hello#8  it aimed at branch "{was}" when you saw it, and at main now' in desk.text


def test_one_that_github_aimed_at_the_default_branch_once_the_lower_one_had_merged_still_lands(desk):
    upper, lower = stacked(desk)
    upper.update(baseRefName="main", onto=None)
    lower["state"] = "MERGED"
    assert lands(desk.say("1")) == ["hello#8"]


# --- a range that runs on into another section ---

def sections(desk):
    """Rows 1 and 2 to merge, 3 and 4 finished drafts, 5 to be repaired."""
    for number in (1, 2):
        desk.put("merge", desk.pr(number))
    for number in (3, 4):
        desk.put("drafts", desk.pr(number, isDraft=True))
    desk.put("fix", desk.pr(5, **RED))


def test_a_range_across_the_drafts_asks_whether_they_were_read(desk):
    sections(desk)
    assert lands(desk.say("1-5")) == ["hello#1", "hello#2"]
    assert ("hello#3, hello#4  a draft, which your range took along: if you have read it, name it by itself"
            in desk.text)


@pytest.mark.parametrize("what, expected", [
    (["3-4"], ["hello#3", "hello#4"]), (["1-3"], ["hello#1", "hello#2", "hello#3"]), (["1-5", "4"], ["hello#1", "hello#2", "hello#4"])])
def test_drafts_that_were_meant_land(desk, what, expected):
    sections(desk)
    assert lands(desk.say(*what)) == expected


def test_a_draft_that_was_not_finished_on_the_list_is_no_part_of_a_range(desk):
    """Its checks have passed since. The list had it under "Waiting", marked as a draft."""
    desk.put("merge", desk.pr(1))
    desk.put("waits", desk.pr(2, isDraft=True))
    assert lands(desk.say("1-2")) == ["hello#1"]
    assert "hello#2  a draft, which your range took along" in desk.text
    assert lands(desk.say("1", "2")) == ["hello#1", "hello#2"]


def test_what_the_settings_leave_alone_is_no_part_of_a_range_from_above(desk):
    """To land one, the user names it: the heading of those says so."""
    desk.put("merge", desk.pr(1))
    desk.put("left", desk.pr(2))
    desk.put("left", desk.pr(3))
    assert lands(desk.say("1-3")) == ["hello#1"]
    assert "hello#2, hello#3  one that your settings leave alone, which your range took along" in desk.text
    assert lands(desk.say("1", "2-3")) == ["hello#1", "hello#2", "hello#3"]


# --- an approval that says more than yes ---

def test_what_an_approval_says_only_since_the_list_is_asked_about(desk):
    """Of two that were shown, one may be answered since: that leaves nothing new."""
    late, seen = desk.pr(1), desk.pr(2, approval=['@mona: "not before noon"', '@hubot: "watch the logs"'])
    desk.put("merge", late)
    desk.put("merge", seen)
    late["approval"] = ['@mona: "rename it"']
    desk.rows[0]["prs"][0]["approval"] = []
    seen["approval"] = seen["approval"][1:]
    assert lands(desk.say("1-2")) == ["hello#2"]
    assert 'hello#1  first read @mona: "rename it", which the list did not show' in desk.text


# --- somebody took it up since ---

def test_a_named_one_that_a_session_is_on_lands_and_the_text_says_so(desk, monkeypatch, load):
    three(desk)
    monkeypatch.setattr(load("sets"), "at_work", lambda pr, *_: 'session "garden" is on it' if pr["ref"] == "hello#8" else "")
    assert lands(desk.say("1-2")) == ["hello#7", "hello#8"]
    assert desk.text.count("garden") == 1
    assert ('  octocat/hello: hello#7 and hello#8 joined, checked once\n'
            '    (hello#8: session "garden" is on it; you named it all the same)\n') in desk.text


# --- several in one row ---

def test_a_number_agrees_to_the_deploys_of_its_whole_row(desk):
    desk.settings(DEPLOYS)
    desk.put("merge", desk.pr(7))
    desk.put("merge", desk.pr(8), desk.pr(9), deploys=["the public blog"])
    assert lands(desk.say("2", deploy=["2"])) == ["hello#8", "hello#9"]


# --- mistakes in the settings ---

def test_a_mistake_about_some_repos_holds_only_those(desk):
    three(desk)
    desk.settings('version = 1\n[repo."octocat/hel*"]\nreview = "huge"\n')
    assert lands(desk.say("1-3")) == ["notes#3"]
    assert ("hello#7, hello#8  your settings have a mistake about its repo, mend it first: "
            'user.toml, [repo."octocat/hel*"]') in desk.text


def test_a_mistake_about_everything_holds_everything(desk):
    three(desk)
    desk.settings("not a settings file")
    assert lands(desk.say("1-3")) == []
    assert "hello#7, hello#8, notes#3  your settings have a mistake about its repo, mend it first: user.toml can't" in desk.text


def test_a_mistake_in_your_own_words_holds_nothing(desk):
    three(desk)
    desk.settings("version = 1\n")
    (desk.state.parent / "config/words").mkdir(parents=True)
    (desk.state.parent / "config/words/chekc.md").write_text("Say it in one line.")
    assert lands(desk.say("1-3")) == ["hello#7", "hello#8", "notes#3"]


# --- what is read, said and noted ---

def test_a_failed_read_lands_nothing_and_notes_nothing(desk, load, monkeypatch):
    three(desk)

    def broken(*_):
        raise desk.refused("GitHub did not answer")
    monkeypatch.setattr(load("my_prs"), "reread", broken)
    with pytest.raises(desk.refused, match="GitHub did not answer"):
        desk.say("1")
    assert not (desk.state / "yes.jsonl").exists()


def test_it_rereads_the_repos_the_yes_is_about_and_no_others(desk):
    three(desk)
    desk.say("1")
    assert desk.reads == [[url(7), url(8)]]


def test_with_nothing_to_land_nothing_is_read(desk):
    three(desk)
    desk.say("1", but=["1"])
    assert desk.reads == []


def test_the_whole_text(desk):
    three(desk)
    desk.put("merge", desk.pr(4, "octocat/blog", marker="the public blog"))
    desk.say("1-4", said="merge 1-3\nand  the blog")
    assert desk.text == """\
Understood: land hello#7, hello#8, notes#3, blog#4.   Your words: "merge 1-3 and the blog"
Lands now, repos side by side:
  octocat/hello: hello#7 and hello#8 joined, checked once
  octocat/notes: notes#3
Asks you first:
  blog#4  its merge deploys: the public blog. Say "deploy blog#4"
software-factory land 1"""


def test_the_text_repeats_an_agreed_deploy_and_says_when_nothing_lands(desk):
    p = desk.put("merge", desk.pr(4, "octocat/blog", marker="the public blog"))
    desk.say("1", deploy=["1"])
    assert desk.text.startswith("Understood: land blog#4; deploy blog#4.   Your words: ")
    p["state"] = "MERGED"
    desk.say("1", deploy=["1"])
    assert "\nNothing lands now.\n" in desk.text
    desk.say("1", but=["1"])
    assert desk.text.startswith("Understood: land nothing.   ") and desk.text.endswith("\nNothing lands now.")


def test_the_last_line_names_the_note_of_this_very_yes(desk):
    three(desk)
    for number in (1, 2, 3):
        assert desk.say("1").number == number and desk.text.endswith(f"\nsoftware-factory land {number}")
    assert len(desk.noted()) == 3


@pytest.mark.parametrize("change", [
    {}, {"settings": 'version = 1\n[repo."octocat/hello"]\nperson_checks = {"UI Review" = "accept the new screenshots"}\n'},
    {"settings": 'version = 1\n[repo."octocat/hello"]\nbefore_merge = {when = "plan/", unless = "apply", say = "apply"}\n'},
    {"pr": {"reviewDecision": "APPROVED"}}, {"methods": False}, {"pr": {"title": "a merge of main came in"}}],
    ids=["joined", "a check is a person's", "a step before the merge", "approved", "no merge commits", "a newer commit"])
def test_several_of_a_repo_are_joined_unless_each_needs_more_than_a_check(desk, change):
    first = three(desk)[0]
    first.update(change.get("pr", {}))
    if "title" in change.get("pr", {}):
        desk.push(first, commit("b1" * 20, "Merge branch 'main' into feat/7"))
    if "methods" in change:
        desk.no_merge_commits()
    desk.settings(change.get("settings", "version = 1\n"))
    assert lands(desk.say("1-2")) == ["hello#7", "hello#8"]
    assert ("hello#7 and hello#8 joined, checked once" in desk.text) == (not change)
    assert change == {} or "octocat/hello: hello#7, then hello#8\n" in desk.text


def rules(*those):
    return {"rules": {"nodes": [{"type": kind, "parameters": given} for kind, given in those]}}


@pytest.mark.parametrize("branch, together", [
    (rules(("PULL_REQUEST", {"allowedMergeMethods": ["SQUASH"]})), False),
    (rules(("REQUIRED_LINEAR_HISTORY", None)), False),
    ({"refUpdateRule": {"requiresLinearHistory": True}}, False),
    (rules(("PULL_REQUEST", {"allowedMergeMethods": ["MERGE", "SQUASH"]}), ("REQUIRED_STATUS_CHECKS", {})), True)],
    ids=["squash only", "a linear history", "a linear history, protected", "merge commits among others"])
def test_the_default_branch_too_has_to_take_merge_commits(desk, branch, together):
    three(desk)
    for pr in desk.github.values():
        pr["baseRepository"]["defaultBranchRef"].update(branch)
    desk.say("1-2")
    assert ("hello#7 and hello#8 joined, checked once" in desk.text) == together


def test_every_yes_is_noted(desk):
    first, second, third = three(desk)
    desk.push(second, commit("b1" * 20))
    third["marker"] = "the notes"
    desk.say("1-3", deploy=["3"], said='merge 1-3,\nand "deploy" 3')
    desk.say("hello#8", said="and 8")
    assert desk.noted() == [
        {"at": 1798127000, "session": "here", "said": 'merge 1-3,\nand "deploy" 3',
         "lands": [{"url": url(7), "sha": first["headRefOid"], "after": [], "holds": [], "then": []},
                   {"url": url(3, NOTES), "sha": third["headRefOid"], "after": [], "holds": [], "then": []}],
         "deploys": [url(3, NOTES)], "asked": [url(8)]},
        {"at": 1798127000, "session": "here", "said": "and 8",
         "lands": [], "deploys": [], "asked": [url(8)]}]
