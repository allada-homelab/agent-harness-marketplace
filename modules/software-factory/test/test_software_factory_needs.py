"""scripts/needs.py: the list that ends a reply, from the sidebar's rows, the files of the factory and the proofs of the
user's pull requests. What the sidebar shows is the test's own; how it reads user.md is the real thing."""
import json
import os
import re
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

HOUR = 3600
PROOF = "   - proof: dual review: not shown · /simplify: not needed (5 lines) · local test: not shown · live: NOT run"
USER = """## Focus order

- EX-7 share button shown to people who may not share (off hold 2026-12-23, their word)
- EX-9 key rotation
- hello#2 EX-8 empty lines

## Waiting on you

- EX-7: pick the fix [hide it (recommended), say why] | https://notes.example/x7 (since 2026-12-22)
- EX-6: choose the page size on hello#6 | https://notes.example/x6 (since 2026-12-22)
"""


def link(number, repo="octocat/hello"):
    return f"https://github.com/{repo}/pull/{number}"


def pull(number, title, who="others", draft=False, step="", action="waits for a review", tickets=()):
    return {"url": link(number), "title": title, "who": who, "draft": draft, "step": step, "action": action,
            "tickets": [*tickets], "branch": f"b{number}", "since": 1798127000 - 2 * HOUR, "approved": step == "merge",
            "approval": "", "decision": None}


@pytest.fixture
def needs(load, world, utc, monkeypatch, capsys):
    """`shows(ready=[row, …])`: what the sidebar shows; `run("--all")`: the lines printed, and those for the main
    session. Four items are listed, and four pull requests are open: hello#1 and hello#2 wait for the user, hello#3 for
    others, and hello#4 is still being built."""
    module, store, sidebar = load("needs"), load("store"), load("sidebar")
    monkeypatch.setattr(module.time, "time", lambda: world.now)
    clone = world.tmp / "code/hello/.git/config"
    clone.parent.mkdir(parents=True)
    clone.write_text('[remote "origin"]\n\turl = git@github.com:octocat/hello.git\n')
    world.settings(user=f'version = 1\nclones = ["{world.tmp}/code/*"]\n[on]\nparts = ["linear"]\n')
    ticket = {"url": "", "part": "linear", "prs": [], "repo": None, "repo_path": None, "closes": None, "due": None,
              "priority": 0, "mine": True, "trusted": True, "state": "open", "status": "Todo", "done": False,
              "landed": False, "groomed": True, "picked": True, "needs_input": False, "needs": [], "blocked_by": [],
              "group": None}
    store.save(store.ITEMS(), {**load("items").BEFORE, "written_at": load("items").iso(world.now), "suggested": [],
                               "done": ["EX-5"], "tickets": {
        key: {**ticket, "title": title} for key, title in
        (("EX-6", "Page size"), ("EX-7", "The tracker's title of seven"), ("EX-8", "Retry a failed import"),
         ("EX-9", "Rotate the key"))}})
    store.save(store.READS(), {"parts": {"linear": {"read": world.now}}})
    store.save(store.WATCH(), {
        "hello#1": pull(1, "api: keep the healthy tools", "you", step="merge", action="approved and green: merge"),
        "hello#2": pull(2, "fix(chat): drop empty lines", "you", True, "draft", "a finished draft", ["EX-8"]),
        "hello#3": pull(3, "web: name the reason for a refusal"),
        "hello#4": pull(4, "web: still being built", draft=True, action="still running: test")})
    os.utime(store.WATCH(), (world.now, world.now))
    store.USER().write_text(USER)
    view = {name: [] for name in ("ready", "asks", "yours", "stalled", "agents", "waiting", "next", "folds",
                                  "sets")} | {"paused": ""}
    links = {f"hello#{n}": link(n) for n in range(1, 5)}

    def github(number, repo="octocat/hello"):
        world.answers({"number": number, "url": link(number, repo), "title": "x", "body": "Live: NOT run",
                       "headRefName": "x", "headRefOid": "a100000000", "changedFiles": 1,
                       "files": [{"path": "a.py", "additions": 5, "deletions": 0}],
                       "commits": [{"oid": "a100000000", "messageBody": ""}]}, "pr view", link(number, repo))

    really = sidebar.current

    def shows(**parts):
        monkeypatch.setattr(sidebar, "current", lambda now: {
            **view, **parts, "links": {**links, **parts.get("links", {})}})

    def run(*argv):
        module.main([*argv])
        said = capsys.readouterr()
        return said.out.splitlines(), said.err.splitlines()

    shows(asks=[sidebar.row(key="EX-7", what="pick the fix [hide it (recommended), say why]", age="12-22",
                             url="https://notes.example/x7")])
    return SimpleNamespace(shows=shows, run=run, row=sidebar.row, github=github, store=store, asked=world.asked,
                           now=world.now, shows_what_it_does=lambda: monkeypatch.setattr(sidebar, "current", really))


# --- the list

def test_the_list_says_how_many_decisions_there_are_and_ends_with_the_options_of_each(needs):
    row = needs.row
    needs.github(1), needs.github(2)
    needs.shows(ready=[row(key="hello#1", title="keep them", what="approved and green: merge", age="2h", url=link(1))],
                asks=[row(key="EX-7", what="pick the fix [hide it (recommended), say why]", age="12-22",
                          url="https://x.example"),
                      row(key="EX-9", what="log in to the key store [you]", why="due Thu 12-31", age="12-20"),
                      row(key="hello#2", what="read it and approve", age="2h", url=link(2)),
                      row(key="demo", title="look at it (2026-12-20)", what="answer: which color? [blue (recommended), "
                                                                            "green]", who="hello-1")],
                reviews=[row(key="notes#80", title="ann's change", what="ann", age="2h", url="https://y.example",
                             drafted=True),
                         row(key="notes#81", title="ben's change", what="ben", approvable=True),
                         row(key="notes#82", title="cy's change", what="cy")])
    out, err = needs.run()
    assert out == [
        "### Needs you now (7): 6 decisions, 1 step",
        f"1. **hello#1 keep the healthy tools** · for 2h · {link(1)}", "   - approved and green: merge", PROOF,
        "2. **EX-7 share button shown to people who may not share** · since 12-22 · https://x.example",
        "   - pick the fix",
        f"3. **hello#2 drop empty lines** · for 2h · {link(2)}", "   - read it and approve", PROOF,
        "4. **demo look at it**", "   - answer: which color? · hello-1",
        "5. **notes#80 ann's change** · for 2h · https://y.example", "   - ann: your drafted review has comments",
        "6. **notes#81 ben's change**", "   - ben: your drafted review found nothing",
        "7. **EX-9 key rotation** · due Thu 12-31 · since 12-20", "   - log in to the key store",
        "",
        "### ⚡ Quick answers",
        "1. Merge hello#1 keep the healthy tools: [yes (recommended), no]",
        "2. EX-7 share button shown to people who may not share: pick the fix: [hide it (recommended), say why]",
        "3. Approve hello#2 drop empty lines: [yes (recommended), no]",
        "4. demo look at it: which color? [blue (recommended), green]",
        "5. notes#80 ann's change: ann: your drafted review has comments: [approve, comment (recommended), changes, "
        "skip]",
        "6. notes#81 ben's change: ben: your drafted review found nothing: [approve (recommended), skip]"]
    assert len([call for call in needs.asked() if call.startswith("pr view")]) == 2


@pytest.mark.parametrize("what, options", [
    ("which one? [A small, B whole (recommended), C none]", "[A small, B whole (recommended), C none]"),
    ("paused ended 12-23: resume, extend or clear", "[resume (recommended), extend, clear]"),
    # none, no mark, two marks, a mark with more in it, only one option, and a link
    *((what, "[OPTIONS MISSING]") for what in (
        "give your input", "which? [a, b]", "which? [a (recommended), b (recommended)]",
        "which? [a (recommended: small), b]", "which? [a (recommended)]", "as in [a (recommended), b](https://x.example)")),
    # the questions of a PR's own text
    ('asks you: "in French too? [no (recommended), yes]"', "[no (recommended), yes]"),
    ('read it and approve; asks you: "in French too? [no (recommended), yes]"',
     "[yes (recommended), no] and [no (recommended), yes]"),
    ('read it and approve; asks you: "in French too?"',
     "[yes (recommended), no] and [OPTIONS MISSING]")])
def test_each_decision_has_its_options_or_says_that_they_are_missing(needs, what, options):
    needs.shows(asks=[needs.row(key="EX-9", what=what)])
    out, err = needs.run()
    assert out[0] == "### Needs you now (1): 1 decision" and out[-1].endswith(f" {options}")
    assert any("no options: end its words with" in text for text in err) is ("MISSING" in options)


@pytest.mark.parametrize("key, what", [
    ("EX-9", "open it with `claude attach 1a2b` [you]"), ("", "nothing can start · EX-9: needs input"),
    ("hello#3", "clear the check: UI Review"), ("hello#3", "GitHub does not let it merge (blocked): look at its page")])
def test_a_step_that_is_no_decision_has_no_quick_answer(needs, key, what):
    needs.github(3)
    needs.shows(asks=[needs.row(key=key, what=what)])
    out = needs.run()[0]
    assert out[0] == "### Needs you now (1): 1 step" and not any("Quick answers" in text for text in out)
    assert key or out[1:] == ["1. **nothing can start**", "   - EX-9 (key rotation): needs input"]


def test_a_workers_question_about_a_pull_request_is_a_decision(needs):
    needs.github(3)
    needs.shows(asks=[needs.row(key="hello#3", what="answer: blue or green?")])
    assert needs.run()[0][-1].endswith("blue or green? [OPTIONS MISSING]")


def test_an_ask_without_an_item_is_called_by_its_first_words(needs):
    more = "places that send a null character to the database as it is, so that a user reads only 'Failed to rename'"
    needs.shows(asks=[needs.row(what=f"Gap beside EX-7, other forms: {more} [this PR (recommended), new PR, item, drop]",
                                age="12-22", url="https://x.example")])
    assert needs.run()[0] == [
        "### Needs you now (1): 1 decision",
        "1. **Gap beside EX-7 (share button shown to people who may not share), other forms** · since 12-22 · "
        "https://x.example",
        f"   - {more}", "", "### ⚡ Quick answers",
        "1. Gap beside EX-7, other forms: [this PR (recommended), new PR, item, drop]"]


def test_the_offer_to_groom_is_the_last_also_below_the_reviews_to_send(needs):
    needs.shows(asks=[needs.row(key="EX-9", what="say when"), needs.row(what="groom the backlog: 4 not groomed")],
                reviews=[needs.row(key="notes#80", title="a list", what="ann", drafted=True)])
    out = needs.run()[0]
    assert [text.split(" ")[1] for text in out[out.index("### ⚡ Quick answers") + 1:]] == ["EX-9", "notes#80", "groom"]
    assert out[-1] == "3. groom the backlog: [yes (recommended), no]"


def test_nothing_waits(needs):
    needs.shows()
    needs.store.USER().unlink()
    assert needs.run("--all") == (["### Needs you now: nothing"], [])


def test_its_first_line_says_that_everything_is_paused(needs):
    needs.shows(paused="Everything is paused")
    assert needs.run("--all")[0][:3] == ["Everything is paused", "", "### Needs you now: nothing"]


def test_the_values_of_an_items_points_are_its_options(needs):
    needs.shows(asks=[needs.row(key="EX-9", what="set points? (recommended 2: one file)", choices=[
        {"label": "1", "prompt": ""}, {"label": "2 (rec)", "prompt": ""}, {"label": "skip", "prompt": ""}])])
    assert needs.run()[0][-1] == ("1. EX-9 key rotation: set points? (recommended 2: one file): "
                                  "[1, 2 (recommended), skip]")


# --- what each one is

def listed(out):
    """Each ask of the list as one line: what it is, then what is owed."""
    return re.split(r"\n?\d+\. ", "\n".join(out[1:]).partition("\n\n")[0].replace("\n   - ", " · "))[1:]


@pytest.mark.parametrize("key, what, said", [
    # a row about several, and one that is paused with others
    ("EX-7 EX-9", "which one first?",
     "**EX-7 (share button shown to people who may not share) EX-9 (key rotation)** · which one first?"),
    ("EX-6 +2", "paused ended 12-23", "**EX-6 +2 the freeze** · paused ended 12-23"),
    # what is named in the words: once, never the row's own, and only what is known
    ("EX-9", "after EX-8, EX-9, EX-8, EX-5 and UTF-8", "**EX-9 key rotation** · after EX-8 (Retry a failed import), EX-9, "
                                                      "EX-8, EX-5 and UTF-8"),
    ("EX-9", "not mona/hello#4 but hello#4", "**EX-9 key rotation** · not mona/hello#4 but hello#4 (still being built)"),
    # a link stays one
    ("EX-9", f"answer 1 review comment: [1]({link(4)}#discussion_r1)",
     f"**EX-9 key rotation** · answer 1 review comment: [1]({link(4)}#discussion_r1)")])
def test_everything_named_stands_with_what_it_is(needs, key, what, said):
    needs.shows(asks=[needs.row(key=key, title="the freeze", what=what)])
    assert listed(needs.run()[0]) == [said]


def test_the_words_of_the_order_come_before_the_trackers_when_the_line_is_about_one(needs):
    text = "## Focus order\n- EX-7 the button\n- EX-8 + EX-5 imports and keys\n- EX-6 [hold]\n"
    needs.store.USER().write_text(text)
    needs.shows(asks=[needs.row(key=f"EX-{n}", title="?", what="go?") for n in (5, 6, 7, 8)])
    assert listed(needs.run()[0]) == ["**EX-5 imports and keys** · go?", "**EX-6 Page size** · go?",   # EX-5 is over
                                      "**EX-7 the button** · go?", "**EX-8 Retry a failed import** · go?"]


def test_long_words_are_cut_where_something_is_only_mentioned(needs):
    needs.store.USER().write_text(f"## Focus order\n- EX-8 {'word ' * 20}\n")
    needs.shows(asks=[needs.row(key="EX-9", what="", blocked="blocked by EX-8 (todo)")])
    assert listed(needs.run()[0]) == [f"**EX-9 Rotate the key** · blocked by EX-8 ({'word ' * 11}...) (todo)"]


def test_a_teammates_and_a_merged_pull_request_have_their_titles_too(needs):
    needs.store.save(needs.store.REVIEWS(), {"prs": {link(80, "octocat/notes"): {"title": "api: a faster list"}}})
    merged = {"url": link(90), "title": "web: a live one", "merged": "2026-12-20T09:00:00Z"}
    needs.store.save(needs.store.LIVE(), {"prs": {link(90): merged}})
    needs.shows(asks=[needs.row(key="EX-9", what="wait for notes#80, as hello#90 did?")],
                links={"notes#80": link(80, "octocat/notes"), "hello#90": link(90)})
    assert listed(needs.run()[0]) == ["**EX-9 key rotation** · wait for notes#80 (a faster list), as hello#90 (a live "
                                      "one) did?"]


# --- the proof

def test_github_down_the_list_stays_and_the_proof_says_why(needs):
    needs.shows(ready=[needs.row(key="hello#1", what="merge")], asks=[needs.row(key="EX-9", what="say when")])
    first, second = listed(needs.run()[0])
    assert first.startswith("**hello#1 keep the healthy tools** · merge · proof: not read: GitHub could not be read")
    assert second == "**EX-9 key rotation** · say when"


def test_a_draft_that_is_still_being_built_has_no_proof_and_a_ready_one_has(needs):
    needs.github(3)
    needs.shows(agents=[needs.row(key="hello#4", what="building", who="hello-1", meta="no agent on it")],
                waiting=[needs.row(key="hello#3", what="waits for a review", age="2h", url=link(3))])
    assert needs.run("--all")[0] == [
        "### Moving (1)", "- hello#4 still being built · building · no agent on it · hello-1", "",
        "### Waiting on others (1)",
        f"- hello#3 name the reason for a refusal · waits for a review · for 2h · {link(3)}", PROOF.replace("- ", ""), "",
        "### Needs you now: nothing"]


# --- what a number answers to

@pytest.fixture
def kept(needs, world):
    """What `software-factory yes` finds of the last list: {number: (pull request, its commit), or what it asks}."""
    def read():
        saved = json.loads((world.state / "lists/here.json").read_text())
        return {row["n"]: next(((pr["ref"], pr["sha"]) for pr in row["prs"]), row["section"]) for row in saved}
    return read


def test_the_number_of_a_merge_is_for_the_commit_shown_and_any_other_for_what_it_asks(needs, world, node, kept):
    open_now = [node(n, headRefOid=f"{n}" * 40, isDraft=n == 2) for n in (1, 2, 3)]
    world.answers([{"data": {"search": {"pageInfo": {"hasNextPage": False}, "nodes": open_now}}}], "search(")
    needs.shows(ready=[needs.row(key="EX-9", what="say when"), needs.row(key="hello#1", what="merge")],
                asks=[needs.row(key="hello#2", what="read it and approve")])
    needs.run()
    assert kept() == {1: "say when", 2: ("hello#1", "1" * 40), 3: "read it and approve"}


def test_a_step_for_after_the_merge_is_not_shown_so_no_yes_here_agrees_to_it(needs, world, node):
    world.answers([{"data": {"search": {"pageInfo": {"hasNextPage": False}, "nodes": [
        node(1, body="Then: make seed")]}}}], "search(")
    needs.shows(ready=[needs.row(key="hello#1", what="merge")])
    assert "make seed" not in "".join(needs.run()[0])
    assert json.loads((world.state / "lists/here.json").read_text())[0]["prs"][0]["then"] == []


@pytest.mark.parametrize("asks", ["answer: rename the old field too?", "paused ended 12-24: resume, extend or clear"])
def test_a_yes_to_something_else_about_a_pull_request_that_could_merge_is_no_merge(needs, world, node, kept, asks):
    world.answers([{"data": {"search": {"pageInfo": {"hasNextPage": False}, "nodes": [node(1)]}}}], "search(")
    needs.shows(ready=[needs.row(key="hello#1", what="merge")], asks=[needs.row(key="hello#1", what=asks)])
    needs.run()
    assert kept() == {1: ("hello#1", node(1)["headRefOid"]), 2: asks}
    needs.shows(asks=[needs.row(key="hello#1", what=asks)])
    needs.run()
    assert kept() == {1: asks}


@pytest.mark.parametrize("key, asked, left", [
    ("EX-9", False, {1: "say when"}), ("hello#2", False, {1: "say when"}), ("hello#1", True, {})])
def test_numbers_that_cannot_land_anything_name_no_pull_request(needs, world, kept, key, asked, left):
    """Those of the list before must not be left behind. For hello#1, which could be merged, GitHub is down."""
    (world.state / "lists").mkdir()
    (world.state / "lists/here.json").write_text('[{"n": 1, "prs": [{"ref": "hello#7", "sha": "a7"}]}]')
    needs.shows(ready=[needs.row(key=key, what="say when")])
    assert len(needs.run()[0]) > 1 and kept() == left
    assert any("search(" in call for call in needs.asked()) is asked


# --- all the open work

def test_all_open_work_stands_above_the_list_by_its_state(needs):
    row = needs.row
    one = [row(key="EX-9", what="x")]
    needs.shows(asks=one, agents=one, stalled=one, waiting=one, yours=one, sets=[row(key="notes", what="1 of 3 done")],
                next=[*one, row(key="EX-7", what="your turn: pick the fix")],
                folds=[{"id": "low", "label": "tidy the notes (2026-12-01) (low)", "rows": one}])
    out = needs.run("--all")[0]
    assert [text for text in out if text.startswith("#")] == [
        "### Sets (1)", "### Moving (2)", "### Waiting on others (1)", "### In your hands (1)", "### Not started (1)",
        "### Set aside (1)", "### Needs you now (1): 1 decision", "### ⚡ Quick answers"]
    assert "- tidy the notes (low)" in out
    assert [text for text in needs.run()[0] if text.startswith("#")] == [
        "### Needs you now (1): 1 decision", "### ⚡ Quick answers"]


def test_what_merged_today_stands_with_what_its_live_check_says(needs):
    def pr(number, title, state, say, merged="2026-12-24T09:00:00Z"):
        return {"url": link(number), "title": title, "merged": merged, "state": state, "say": say}

    prs = [pr(90, "web: a live one", "live", "in production since 14:02"),
           pr(91, "api: a slow one", "waiting", "its deploy starts at 18:00"),
           pr(92, "api: broken", "failed", "step 3 of its deploy failed"),
           pr(93, "api: yesterday", "waiting", "still", "2026-12-23T23:59:00Z")]
    needs.store.save(needs.store.LIVE(), {"prs": {one["url"]: one for one in prs}})
    needs.shows()
    assert needs.run("--all")[0] == [
        "### Merged today, in repos with a live check (3)",
        f"- hello#90 a live one · in production since 14:02 · {link(90)}",
        f"- hello#91 a slow one · its deploy starts at 18:00 · {link(91)}",
        f"- hello#92 broken · step 3 of its deploy failed; to undo the merge: gh pr revert {link(92)} · {link(92)}",
        "", "### Needs you now: nothing"]


# --- what the main session puts right first

def test_what_is_wrong_with_the_factory_itself_is_no_ask(needs):
    wrong = '"EX-9 [due Friday]": [due Friday] has to look like [due 2026-12-30]'
    needs.shows(asks=[needs.row(key="PR watcher", what="stopped: the rows may be old", age="3h"),
                       needs.row(key="user.md", what=wrong),
                       needs.row(key="EX-7", what="pick the fix [hide it (recommended), say why]")],
                tagsNote="some items were read too long ago")
    out, err = needs.run()
    assert out[0] == "### Needs you now (1): 1 decision" and out[1].startswith("1. **EX-7 ")
    assert err[:3] == [
        "FIX FIRST: PR watcher: stopped: the rows may be old: start it, then run this again",
        f"FIX FIRST: user.md: {wrong}: mend it, then run this again",
        "FIX FIRST: some items were not read for two hours: call software_factory_refresh, then run this again"]


def test_an_ask_that_the_sidebar_leaves_out_is_named_but_not_one_that_is_paused(needs):
    lost = ("FIX FIRST: not in the list, because its pull request has a row of its own or is closed: "
            '"EX-6 choose the page size on hello#6". Take that line out of user.md; when they still owe an answer, '
            "start it with words and name no pull request")
    needs.store.save(needs.store.WATCH(), {"hello#6": pull(6, "web: page size")})
    assert needs.run()[1] == [lost]
    for name, left in (("EX-6", HOUR), ("octocat/hello#6", HOUR), ("EX-6", -HOUR)):
        pause = {"until": needs.now + left, "note": "", "set": 0}
        needs.store.save(needs.store.PAUSES(), {name: pause})
        assert needs.run()[1] == ([] if left > 0 else [lost])


def test_an_argument_that_it_does_not_know_is_refused(needs):
    with pytest.raises(SystemExit):
        needs.run("hello#7")


# --- with the real sidebar

def test_the_list_from_the_files_of_the_factory(needs, world, monkeypatch):
    """One ask is past the sidebar's first three, and the pull request of another hides it."""
    needs.shows_what_it_does()
    needs.github(1), needs.github(2), needs.github(3)
    monkeypatch.setenv("SWITCHBOARD_HOME", str(world.tmp))
    with closing(sqlite3.connect(world.tmp / "switchboard.db")) as db:
        db.executescript("""CREATE TABLE sessions (id, name, pid, last_seen, ended_at, branch, doing);
            CREATE TABLE leases (resource, holder, holder_name, purpose, since, expires);""")
    needs.store.USER().write_text("""## Focus order
- EX-7 share button shown to people who may not share
- hello#2 EX-8 empty lines
- EX-9 key rotation
- EX-6 page size [hold]

## Waiting on you
- EX-7: pick the fix [hide it (recommended), say why] | https://notes.example/x7 (since 2026-12-22)
- EX-9: rotate it before EX-6? [yes, no (recommended)] | https://notes.example/x9 (since 2026-12-20)
- EX-6: write the plan [you] | https://notes.example/x6 (since 2026-12-19)
- EX-8: choose the words | https://notes.example/x8 (since 2026-12-22)
""")
    asks = ["### Needs you now (5): 4 decisions, 1 step",
            f"1. **hello#1 keep the healthy tools** · for 2h · {link(1)}", "   - approved and green: merge", PROOF,
            f"2. **hello#2 drop empty lines** · for 2h · {link(2)}", "   - read it and approve", PROOF,
            "3. **EX-7 share button shown to people who may not share** · since 12-22 · https://notes.example/x7",
            "   - pick the fix",
            "4. **EX-9 key rotation** · since 12-20 · https://notes.example/x9", "   - rotate it before EX-6 (page size)?",
            "5. **EX-6 page size** · since 12-19 · https://notes.example/x6", "   - write the plan",
            "", "### ⚡ Quick answers",
            "1. Merge hello#1 keep the healthy tools: [yes (recommended), no]",
            "2. Approve hello#2 drop empty lines: [yes (recommended), no]",
            "3. EX-7 share button shown to people who may not share: pick the fix: [hide it (recommended), say why]",
            "4. EX-9 key rotation: rotate it before EX-6? [yes, no (recommended)]"]
    out, err = needs.run()
    assert out == asks
    assert len(err) == 1 and '"EX-8 choose the words"' in err[0]
    assert needs.run("--all")[0] == [
        "### Waiting on others (2)",
        f"- hello#3 name the reason for a refusal · waits for a review · for 2h · {link(3)}", PROOF.replace("- ", ""),
        f"- hello#4 still being built · still running: test · for 2h · {link(4)}", "", *asks]
