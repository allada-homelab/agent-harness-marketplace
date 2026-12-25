"""scripts/review_queue.py. GitHub's answers stand in a dict by the number of the pull request; the user is octocat."""
import json
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

NOW = 1798127000
URL = "https://github.com/example/app/pull/"
OLD, RECENT = NOW - 7200, NOW + 60   # before and after the list was last looked at


def by(login, kind="User"):
    return {"viewerDidAuthor": login == "octocat", "author": {"__typename": kind, "login": login}}


def review(login, state="COMMENTED", at=OLD, commit="head", **more):
    when = datetime.fromtimestamp(at, UTC).isoformat().replace("+00:00", "Z")
    return {**by(login, **more), "state": state, "submittedAt": when, "commit": commit and {"oid": commit}}


def thread(login, resolved=False):
    return {"isResolved": resolved, "comments": {"nodes": [{"viewerDidAuthor": login == "octocat"}]}}


def pull(author="mona", state="OPEN", draft=False, reviews=(), comments=(), threads=(), pending=None, more_files=False,
         files=(("a.py", 10, 2),)):
    return {"state": state, "isDraft": draft, "title": "Say hello", "headRefOid": "head",
            "viewerDidAuthor": author == "octocat", "author": author and {"login": author},
            "reviews": {"nodes": list(reviews)}, "comments": {"nodes": list(comments)},
            "reviewThreads": {"nodes": list(threads)},
            "pending": {"nodes": [] if pending is None else [{"comments": {"totalCount": pending}}]},
            "files": {"pageInfo": {"hasNextPage": more_files},
                      "nodes": [{"path": path, "additions": a, "deletions": d} for path, a, d in files]}}


def number(url):
    return int(url.rpartition("/")[2])


@pytest.fixture
def queue(load, world, monkeypatch):
    """`github`: {number: a `pull`, None when GitHub shows nothing, or "refused", which fails the question about all}.
    `asked`: the numbers of each question. `prs()`: {number: its entry} of the file."""
    script, github, asked = load("review_queue"), {}, []

    def settings(more="", parts='["slack"]'):
        """The chat is on, and coworkers are asked there."""
        world.settings(user=f'version = 1\n[on]\nparts = {parts}\n[repo."example/*"]\nask = "slack"\n{more}')

    def ask_for(urls, fields):
        assert fields == script.FIELDS
        asked.append([number(url) for url in urls])
        if "refused" in map(github.get, asked[-1]):
            raise load("ship").Fail("GitHub could not be read")
        return {url: github[number(url)] for url in urls}

    def ingest(*numbers, now=NOW, **more):
        return script.ingest("slack", [{"pr": f"{URL}{n}", "at": n, "about": {"ts": f"{n}.5"}, **more}
                                       for n in numbers], now)

    def entries():
        return {number(url): entry for url, entry in script.load()["prs"].items()}

    monkeypatch.setattr(load("my_prs"), "ask_for", ask_for)
    settings()
    return SimpleNamespace(script=script, github=github, asked=asked, prs=entries, settings=settings,
                           ingest=ingest, refresh=lambda now=NOW + 300: script.refresh(now))


# What is on the list

@pytest.mark.parametrize("now, status", [
    (pull(), "open"),
    (pull(comments=[by("hubot", "Bot"), by("mona")], reviews=[review("mona")]), "open"),
    (pull(comments=[by("scribe")]), "open"),                             # under `no_reply`: only a program writes there
    (pull(reviews=[review("octocat", "PENDING")], pending=0), "open"),   # not sent, so nobody else can know of it
    (pull(author=None, comments=[{"viewerDidAuthor": False, "author": None}]), "open"),   # their accounts are gone
    (pull(reviews=[review("ben", "APPROVED")]), None),
    (pull(comments=[by("ben")]), None),
    (pull(author="octocat"), None),
    (pull(state="MERGED"), None),
    (pull(state="CLOSED", reviews=[review("octocat")]), None),
    (pull(reviews=[review("octocat", "CHANGES_REQUESTED")]), "reviewed"),
    (pull(comments=[by("octocat")]), "reviewed"),
    (pull(reviews=[review("ben", "APPROVED"), review("octocat", "APPROVED")]), "reviewed"),
    (None, "unchecked"),
])
def test_what_is_on_the_list(queue, now, status):
    """The same for a PR that is new and for one that was on it."""
    queue.settings('[repo."example/app"]\nno_reply = ["scribe"]\n')
    queue.github |= {1: now, 2: pull()}
    queue.ingest(1, 2)
    assert queue.prs().get(1, {}).get("status") == status
    queue.github[2] = now
    queue.refresh()
    assert queue.prs().get(2, {}).get("status") == status


def test_a_new_one(queue):
    queue.github |= {1: pull(draft=True), 2: pull(reviews=[review("ben")]), 3: pull(comments=[by("octocat")]), 4: None}
    assert queue.ingest(1, 2, 3, 4) == "pull requests to review: 3 new, 1 open, 1 reviewed, 1 could not be read"
    assert queue.prs()[1] == {"title": "Say hello", "author": "mona", "size": "+10/-2", "draft": True, "status": "open",
                              "part": "slack", "at": 1, "about": {"ts": "1.5"}}


def test_the_first_who_asked_counts(queue):
    """Also over several reads, and one that is on the list already is not asked about."""
    queue.github[1] = pull()
    queue.script.ingest("slack", [{"pr": f"{URL}1", "at": 5, "about": "first"},
                                  {"pr": f"{URL}1", "at": 6, "about": "second"}], NOW)
    assert queue.ingest(1) == "pull requests to review: 0 new, 1 open, 0 reviewed, 0 could not be read"
    assert (queue.prs()[1]["at"], queue.prs()[1]["about"]) == (5, "first")
    assert queue.asked == [[1]]


def test_a_part_that_says_only_which_one(queue):
    queue.github[1] = pull()
    queue.script.ingest("slack", [{"pr": f"{URL}1"}], NOW)
    assert (queue.prs()[1]["at"], queue.prs()[1]["about"]) == (NOW, None)


def test_nothing_new(queue):
    """The list is there, so the sidebar can say that nothing waits."""
    queue.ingest()
    queue.refresh()
    assert queue.script.load() == {"checked": NOW + 300, "prs": {}} and queue.asked == []


def test_one_that_can_not_be_read(queue):
    """It keeps what was known, and the others are read all the same."""
    queue.github |= {1: pull(), 2: pull(), 3: pull()}
    queue.ingest(1, 2, 3)
    queue.asked.clear()
    queue.github |= {1: "refused", 2: pull(state="MERGED"), 3: pull(draft=True)}
    queue.refresh()
    assert queue.asked[0] == [1, 2, 3] and sorted(queue.asked[1:]) == [[1], [2], [3]]
    kept = queue.prs()
    assert (kept[1]["status"], kept[1]["title"], kept[1]["about"]) == ("unchecked", "Say hello", {"ts": "1.5"})
    assert 2 not in kept and kept[3]["draft"] is True
    queue.github[1] = pull()
    queue.refresh()
    assert queue.prs()[1]["status"] == "open"


def test_all_are_read_with_one_question(queue):
    queue.github |= {1: pull(), 2: pull()}
    queue.ingest(1, 2)
    queue.refresh()
    assert queue.asked == [[1, 2], [1, 2]]


def test_a_read_and_a_look_at_the_same_time(queue):
    """What a reader put on the list while the watcher looked stays there."""
    queue.github |= {1: pull(), 2: pull()}
    queue.ingest(1)
    looked = queue.script.look

    def meanwhile(*args):
        queue.script.look = looked
        queue.ingest(2)
        return looked(*args)

    queue.script.look = meanwhile
    queue.refresh()
    assert set(queue.prs()) == {1, 2}


def test_an_announcement_during_a_look_stands(queue):
    approvals(queue, reviews=[review("octocat", "APPROVED", RECENT)])
    looked = queue.script.look

    def meanwhile(*args):
        queue.script.main(["announced", f"{URL}21"])
        return looked(*args)

    queue.script.look = meanwhile
    queue.refresh()
    assert queue.script.approvals() == {} and queue.prs()[21]["announced"] is True


def test_a_group_that_leaves_the_step_out(queue):
    queue.github |= {1: pull()}
    queue.ingest(1)
    queue.settings('[groups]\nwork = ["example/*"]\n[steps]\nwork = {off = ["review-others"]}\n')
    queue.refresh()
    queue.ingest(1)
    assert queue.prs() == {} and queue.asked == [[1]]


@pytest.mark.parametrize("more, size", [(False, "+15/-6"), (True, "+15/-6 (100+ files)")])
def test_the_size_is_what_somebody_reads(queue, more, size):
    """Without tests, stories and snapshots."""
    queue.github[1] = pull(more_files=more, files=[
        ("a/x.py", 10, 2), ("README.md", 2, 0), ("ui/X.tsx", 3, 4), ("a/x_test.py", 50, 0), ("ui/X.stories.tsx", 5, 1),
        ("tests/t.py", 9, 9), ("a/conftest.py", 7, 0), ("ui/__snapshots__/X.snap", 99, 9)])
    queue.ingest(1)
    assert queue.prs()[1]["size"] == size


# The user's approval

def approvals(queue, **now):
    queue.github[21] = pull()
    queue.ingest(21)
    queue.refresh(NOW)
    queue.github[21] = pull(**now)
    queue.refresh()
    return [*queue.script.approvals().values()]


SAID = (f"approved by the user: app#21 Say hello (mona) {URL}21, open threads of theirs: 2, about: "
        f'{{"ts": "21.5"}}. Do the step `ask`, then run `software-factory reviews announced {URL}21`')


def test_an_approval_is_said_until_it_was_announced(queue):
    """A comment after it takes nothing back. Only what the user began and nobody resolved counts as open."""
    threads = [thread("octocat"), thread("octocat"), thread("octocat", resolved=True), thread("ben")]
    given = [review("octocat", state, RECENT) for state in ("CHANGES_REQUESTED", "APPROVED", "COMMENTED")]
    assert approvals(queue, reviews=given, threads=threads) == [SAID]
    queue.refresh()
    assert queue.script.approvals() == {f"{URL}21": SAID}
    queue.script.main(["announced", f"{URL}21"])
    queue.refresh()
    assert queue.script.approvals() == {} and queue.prs()[21]["announced"] is True


@pytest.mark.parametrize("reviews", [
    [review("octocat", "APPROVED", OLD)],
    [review("octocat", "APPROVED", RECENT), review("octocat", "CHANGES_REQUESTED", RECENT)],
    [review("octocat", "COMMENTED", RECENT)],
    [review("octocat", "DISMISSED", RECENT)],
    [review("octocat"), review("ben", "APPROVED", RECENT)],
])
def test_what_is_no_new_approval(queue, reviews):
    assert approvals(queue, reviews=reviews) == []


@pytest.mark.parametrize("since", [[review("octocat", "DISMISSED", RECENT)], [
    review("octocat", "APPROVED", RECENT), review("octocat", "CHANGES_REQUESTED", RECENT)]])
def test_an_approval_that_was_taken_back_is_said_no_more(queue, since):
    assert len(approvals(queue, reviews=[review("octocat", "APPROVED", RECENT)])) == 1
    queue.github[21] = pull(reviews=since)
    queue.refresh()
    assert queue.script.approvals() == {}


def test_an_approval_while_the_last_look_was_under_way(queue):
    assert len(approvals(queue, reviews=[review("octocat", "APPROVED", NOW - 60)])) == 1


def test_an_approval_from_before_it_was_on_the_list(queue):
    queue.github[21] = pull(reviews=[review("octocat", "APPROVED", OLD)])
    queue.ingest(21)
    assert queue.script.approvals() == {}


def test_what_a_part_named_waits_while_it_is_off(queue):
    """Its approvals and pushes too. Another part that names one of them meanwhile puts it on the list."""
    queue.github[22] = pull(reviews=[review("octocat", commit="old")])
    queue.ingest(22)
    assert len(approvals(queue, reviews=[review("octocat", "APPROVED", RECENT)])) == 1
    queue.settings(parts='["linear"]')
    assert [queue.script.approvals(), queue.script.rereviews()] == [{}, {}]
    queue.script.ingest("linear", [{"pr": f"{URL}22"}], NOW)
    assert len(queue.script.rereviews()) == 1
    queue.settings()
    assert len(queue.script.approvals()) == 1


@pytest.mark.parametrize("off", ['[groups]\nwork = ["example/*"]\n[steps]\nwork = {off = ["ask"]}\n',
                                 '[repo."example/app"]\nask = "off"\n'])
def test_nobody_is_told_where_the_step_is_left_out(queue, off):
    queue.settings(off)
    assert approvals(queue, reviews=[review("octocat", "APPROVED", RECENT)]) == []
    assert queue.prs()[21]["status"] == "reviewed"


def test_an_announcement_of_one_that_is_gone(queue, capsys):
    queue.script.main(["announced", f"{URL}21"])
    assert capsys.readouterr().out == f"{URL}21 is not on the list of reviews, so there is nothing to remember\n"
    assert queue.prs() == {}


# A push after their review

@pytest.mark.parametrize("reviews, again", [
    ([review("octocat", commit="old")], True),
    ([review("octocat", "CHANGES_REQUESTED", commit=None)], True),   # its author rewrote the branch: the commit is gone
    ([review("octocat", commit="old"), review("octocat")], False),
    ([review("octocat", "APPROVED", commit="old")], False),
    ([review("octocat", "APPROVED", commit="old"), review("octocat", commit="old")], False),
    ([review("octocat"), review("ben", commit="old")], False),
    ([review("octocat", commit="old"), review("octocat", "PENDING")], True),
])
def test_a_push_after_their_review(queue, reviews, again):
    queue.github[21] = pull(reviews=reviews)
    queue.ingest(21)
    assert queue.prs()[21].get("again") == ("head" if again else None)
    assert queue.script.rereviews() == (
        {f"{URL}21 head": f"pushed since the user's review: app#21 Say hello (mona) {URL}21"} if again else {})


@pytest.mark.parametrize("over", [{"draft": True}, {"pending": 0}])
def test_a_push_that_needs_no_second_look_yet(queue, over):
    queue.github[21] = pull(reviews=[review("octocat", commit="old")], **over)
    queue.ingest(21)
    assert queue.prs()[21]["again"] == "head" and queue.script.rereviews() == {}


def test_what_was_true_at_the_last_look_only(queue):
    queue.github[21] = pull(reviews=[review("octocat", commit="old")], pending=3)
    queue.ingest(21)
    assert queue.prs()[21]["pending"] == {"comments": 3}
    queue.github[21] = pull(reviews=[review("octocat")])
    queue.refresh()
    assert not queue.prs()[21].keys() & {"again", "pending"}


def test_two_repos_of_one_name(queue):
    queue.github |= {1: pull(reviews=[review("octocat", commit="old")])}
    queue.script.ingest("slack", [{"pr": f"{URL}1"}, {"pr": "https://github.com/octocat/app/pull/1"}], NOW)
    assert [line.split()[5] for line in queue.script.rereviews().values()] == ["example/app#1", "octocat/app#1"]


# The command

def test_the_question_to_github(load, world):
    """With the real my_prs.py and a fake `gh`."""
    script = load("review_queue")
    script.merge({f"{URL}1": {"at": 1, "about": None}})
    world.answers({"data": {"p0": pull()}}, f'p0:resource(url:"{URL}1")', "viewerDidAuthor", "reviewThreads")
    script.main(["refresh"])
    now = json.loads((world.state / "review-queue.json").read_text())
    assert now["prs"][f"{URL}1"]["status"] == "open" and now["checked"] > NOW - 1e9
