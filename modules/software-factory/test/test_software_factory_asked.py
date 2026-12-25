"""scripts/asked.py: what the user is shown of a set, that only their words start one and let it land, and how one ends. The
items, claims and pull requests lie in the files of `Board`; whether an item may start is tested with the sidebar."""
import json
import re
from types import SimpleNamespace

import pytest
from test_software_factory_sidebar import DAY, FINISHED, NOW, Board, item, lease, picked, pr

URL = "https://github.com/octocat/hello/issues/1"
ON = 'version = 1\n[on]\nparts = ["my-list"]\n'
DEPLOYS = '[repo."octocat/notes"]\ndeploys = { "site/" = "the public notes" }\n'


@pytest.fixture
def desk(load, world, clone, monkeypatch, capsys):
    """`run("notes", "EX-1")`: (the lines that `software-factory set` prints, what it refuses). `board`: the files that
    it reads. `clone("hello", trusted=True)`: a clone of that repo, and whether Claude Code may work there. `marker`:
    what .agents/deploys-on-merge says in each repo."""
    asked, ship = load("asked"), load("ship")
    board = Board(load, world, clone, monkeypatch)
    monkeypatch.setattr(asked, "time", SimpleNamespace(time=lambda: NOW))
    trusts, d = {}, SimpleNamespace(board=board, asked=asked, world=world, marker=None)

    def run(*argv):
        marker = d.marker and {"text": d.marker}
        world.answers({"data": {"repository": {"defaultBranchRef": {"name": "main"}, "marker": marker}}}, "graphql")
        try:
            asked.main(argv)
            wrong = ""
        except ship.Fail as e:
            wrong = str(e)
        except SystemExit:
            return [], capsys.readouterr().err
        return capsys.readouterr().out.splitlines(), wrong

    def clone(name, trusted):
        folder = world.tmp / "code" / name
        (folder / ".git").mkdir(parents=True)
        (folder / ".git/config").write_text(f'[remote "origin"]\n\turl = https://github.com/octocat/{name}.git\n')
        trusts[str(folder)] = {"hasTrustDialogAccepted": trusted}
        (world.claude / ".claude.json").write_text(json.dumps({"projects": trusts}))
        return folder

    d.run, d.clone = run, clone
    return d


def table(lines):
    """The cells of the rows of the table among these lines."""
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines if line.startswith("|")][2:]


def after(lines, heading):
    """The list below the line that starts with `heading`."""
    at = next(n for n, line in enumerate(lines) if line.startswith(heading)) + 1
    return [line.removeprefix("- ") for line in lines[at:lines.index("", at)]]


# ---- what the user sees of it

def test_the_items_stand_in_rounds_each_after_what_it_needs(desk):
    desk.board.items(EX_1=picked(title="Read faster", url=URL), EX_2=picked(title="Write faster", blocked_by=["EX-1"]),
                     EX_3=item(title="Think", blocked_by=["EX-1", "EX-2"]), EX_4=item(title="Rest"))
    lines, _ = desk.run("notes", "EX-3", "EX-2", "EX-1", "EX-4")
    assert lines[0] == "## notes: 4 items, 4 of them can be built"
    assert table(lines) == [
        ["1", f"[EX-1]({URL})", "Read faster", "its build"],
        ["1", "EX-4", "Rest", "a study, then it asks you to pick"],
        ["2", "EX-2", "Write faster", "its build, after EX-1"],
        ["3", "EX-3", "Think", "a study, then it asks you to pick, after EX-1, EX-2"]]
    assert "The longest chain, one after the other: EX-1, EX-2, EX-3" in lines


@pytest.mark.parametrize("keys, says", [(["EX-1", "EX-2"], True), (["EX-1", "EX-3"], False)])
def test_it_says_that_without_landing_by_itself_it_ends_with_the_first_round(desk, keys, says):
    """What comes after another starts only when that one has landed, and until they let the set land each one waits."""
    desk.board.items(EX_1=picked(), EX_2=picked(blocked_by=["EX-1"]), EX_3=picked())
    lines, _ = desk.run("notes", *keys)
    assert ("it gets no further than round 1" in " ".join(lines)) is says


def test_what_cannot_start_stands_apart_with_the_reason_and_so_does_what_waits_for_it(desk):
    desk.board.items(EX_1=picked(trusted=False, title="Share"), EX_2=item(needs_input=True), EX_3=picked(),
                     EX_4=picked(blocked_by=["EX-1"]), EX_5=picked(blocked_by=["EX-99"]), EX_6=picked(mine=False))
    desk.board.user("## Focus order\n\n- EX-3 later [hold]\n")
    lines, _ = desk.run("notes", *(f"EX-{n}" for n in range(1, 7)))
    assert lines[0] == "## notes: 6 items, 0 of them can be built"
    assert after(lines, "Can't start:") == [
        "EX-1 (Share): someone outside your team wrote it",
        "EX-2 (t): give your input",
        "EX-3 (t): it is on hold",
        "EX-4 (t): waits for EX-1, which can't start",
        "EX-5 (t): waits for EX-99, which is not in this set",
        "EX-6 (t): it is assigned to someone else"]


def test_one_that_waits_for_another_is_not_promised_when_it_could_not_start_after_it(desk):
    after_1 = {"blocked_by": ["EX-1"]}
    desk.board.items(EX_1=picked(), EX_2=picked(trusted=False, **after_1), EX_3=picked(**after_1),
                     EX_4=picked(state="started", status="Partly done", **after_1), EX_5=picked(blocked_by=["EX-4"]))
    desk.board.user("## Focus order\n\n- EX-3 later [hold]\n")
    lines, _ = desk.run("notes", *(f"EX-{n}" for n in range(1, 6)))
    assert lines[0] == "## notes: 5 items, 1 of them can be built"
    assert after(lines, "Can't start:") == [
        "EX-2 (t): someone outside your team wrote it",
        "EX-3 (t): it is on hold",
        'EX-4 (t): partly done, and nobody here is on it: name its pull request, or say "go on with EX-4"',
        "EX-5 (t): waits for EX-4, which can't start"]


def test_one_whose_pull_request_waits_for_another_needs_no_start(desk):
    desk.board.items(EX_1=picked(), EX_2=picked(blocked_by=["EX-1"], state="started", status="Doing"))
    desk.board.prs(hello_7=pr(7, "EX-2", say=FINISHED))
    desk.board.set("notes", "EX-1", "EX-2")
    assert table(desk.run()[0])[1][2] == "waits: doing · blocked by EX-1 (todo)"


def test_the_order_that_their_own_list_gives_holds_too(desk):
    desk.board.items(EX_1=picked(), EX_2=picked())
    desk.board.user("## Focus order\n\n- EX-1 later [after EX-2]\n")
    lines, _ = desk.run("notes", "EX-1", "EX-2")
    assert [row[1:2] + row[3:] for row in table(lines)] == [["EX-2", "its build"], ["EX-1", "its build, after EX-2"]]


def test_two_that_wait_for_each_other_cannot_start(desk):
    desk.board.items(EX_1=picked(blocked_by=["EX-2"]), EX_2=picked(blocked_by=["EX-1"]))
    lines, _ = desk.run("notes", "EX-1", "EX-2")
    assert after(lines, "Can't start:") == ["EX-1 (t): waits for EX-2, which can't start",
                                            "EX-2 (t): waits for EX-1, which can't start"]


def test_one_that_somebody_works_on_is_shown_so_and_one_that_is_done_is_left_out(desk):
    desk.board.items(done=["EX-9"], EX_1=picked(), EX_2=picked(blocked_by=["EX-1"]))
    desk.board.people([lease("ticket:EX-1", "factory: 3 build · a")])
    lines, _ = desk.run("notes", "EX-1", "EX-2", "EX-9")
    assert [row[3] for row in table(lines)] == ["is at work: building", "its build, after EX-1"]
    assert "Left out, because it is done: EX-9" in lines


def test_what_a_landing_deploys_is_said_before(desk):
    desk.world.settings(user=ON + DEPLOYS)
    desk.board.items(EX_1=picked(repo="octocat/notes"), EX_2=picked(repo="octocat/hello"), EX_3=picked())
    lines, _ = desk.run("notes", "EX-1", "EX-2", "EX-3")
    assert after(lines, "A merge there deploys") == ["octocat/notes: the public notes (a change in `site/`)"]
    assert ("No repo is named on EX-3: once it is built, it waits for their yes unless it is known what a merge there "
            "deploys.") in lines
    assert ("Not known whether a merge deploys anything: octocat/hello. If one of them does, say so before "
            "anything lands." in lines)


def test_what_will_not_land_by_itself_is_said_before(desk):
    desk.board.items(EX_1=picked(), EX_2=picked(), EX_3=picked())
    desk.board.prs(hello_7=pr(7, "EX-1", say=FINISHED))
    desk.board.set("afternoon", "EX-2")
    desk.asked.write({**desk.asked.live()[0], "name": "evening", "land": "yes", "items": {"EX-3": {}}})
    lines, _ = desk.run("notes", "EX-1", "EX-2", "EX-3")
    assert after(lines, "These wait for your yes, also when") == [
        "EX-1: its pull request hello#7 is older than this set",
        'EX-2: the set "afternoon", which may not land, has it too']


def test_a_repo_that_says_itself_what_it_deploys_counts_too(desk):
    desk.marker = "the public blog\n"
    desk.board.items(EX_1=picked(repo="octocat/blog"))
    lines, _ = desk.run("notes", "EX-1")
    assert after(lines, "A merge there deploys") == ["octocat/blog: the public blog"]
    assert "Not known whether" not in " ".join(lines)


def test_a_folder_that_claude_code_does_not_trust_stops_its_items(desk):
    desk.world.settings(user=ON.replace("\n", f'\nclones = ["{desk.world.tmp}/code/*"]\n', 1))
    desk.clone("hello", trusted=True)
    notes = desk.clone("notes", trusted=False)
    desk.board.items(EX_1=picked(repo="octocat/hello"), EX_2=picked(repo="octocat/notes"),
                     EX_3=picked(repo="octocat/blog"))
    lines, _ = desk.run("notes", "EX-1", "EX-2", "EX-3")
    assert after(lines, "No worker can start here yet") == [
        f"octocat/notes (EX-2): Claude Code does not trust {notes}. Open `claude` there once and agree",
        "octocat/blog (EX-3): `clones` in your settings leads to no clone of it"]


def test_it_ends_with_what_may_land_by_itself_and_nothing_has_started(desk):
    desk.board.items(EX_1=picked())
    lines, _ = desk.run("my notes", "EX-1")
    assert lines[-1].startswith("If you say so, each one that is finished, green and has the review its repo asks for")
    assert "change to hooks, workflows, settings of permissions or agents" in lines[-1]
    assert desk.asked.live() == [] and desk.board()["asks"] == []


@pytest.mark.parametrize("argv, says", [
    (["notes", "EX-77"], "'EX-77' is no open item on your lists: it is done, or no part lists it"),
    (["notes", "hello#7"], "'hello#7' is no open item on your lists"),
    ([" ", "EX-1"], "a set has a name"),
    (["notes", "EX-9"], "all of these are done"),
    (["old", "EX-1"], '"old" goes on already'),
    (["notes", "EX-1", "--said", "yes"], "one of these at a time"),
    (["old", "EX-1", "--end"], "one of these at a time"),
    (["old", "--said", "build", "--land", "yes"], "one of these at a time"),
    (["old", "--land", "yes", "--no-land"], "one of these at a time"),
    (["notes", "--no-land"], 'no set called "notes" goes on'),
    (["notes", "--land", "build these and land what is good"], 'no set called "notes" goes on'),
    (["old", "--land", " "], "the user's own words"),
])
def test_what_it_refuses(desk, argv, says):
    desk.board.items(done=["EX-9"], EX_1=picked())
    desk.board.set("old", "EX-1")
    lines, wrong = desk.run(*argv)
    assert says in wrong and lines == []


def test_items_that_were_read_long_ago_can_not_be_planned(desk):
    desk.board.items(read=3 * 3600, EX_1=picked())
    assert "were not read for two hours" in desk.run("notes", "EX-1")[1]


def test_an_item_may_be_named_as_its_file_writes_it(desk):
    desk.board.items(done=["hello#EX-3"], **{"hello#EX-1a": picked(), "hello#EX-2": picked(), "notes#EX-2": picked()})
    lines, _ = desk.run("notes", "EX-1a", "EX-3")
    assert [row[1] for row in table(lines)] == ["hello#EX-1a"]
    assert "Left out, because it is done: hello#EX-3" in lines
    assert "'EX-2' is no open item on your lists" in desk.run("notes", "EX-2")[1], "two are called so"


# ---- their words

def test_the_users_words_start_what_they_were_shown(desk):
    desk.board.items(EX_1=picked(title="Read faster"), EX_2=item(title="Rest"))
    desk.run("notes", "EX-1", "EX-2")
    lines, _ = desk.run("notes", "--said", "build these and land what is good")
    assert desk.asked.live() == [{"at": NOW, "session": "here", "name": "notes",
                                  "said": "build these and land what is good", "land": None, "unknown": [],
                                  "items": {"EX-1": {"title": "Read faster", "url": ""},
                                            "EX-2": {"title": "Rest", "url": ""}}}]
    assert lines == ['Understood: build the 2 items of "notes".   Your words: "build these and land what is good"',
                     "start build: EX-1 Read faster", "start groom: EX-2 Rest"]


def test_a_second_word_of_theirs_lets_it_land_and_it_stays_the_same_set(desk, monkeypatch):
    desk.board.items(EX_1=picked())
    desk.board.set("notes", "EX-1")
    began = desk.asked.live()
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "the one of the next morning")
    lines, _ = desk.run("notes", "--land", "yes, go ahead")
    assert lines[0] == 'Understood: what is finished of "notes" also lands.   Your words: "yes, go ahead"'
    assert lines[1].startswith("Now take the mark `asks` off each of its finished drafts")
    assert desk.asked.live() == [{**began[0], "land": "yes, go ahead"}]
    assert desk.run()[0][2] == 'build: "build them" · land: "yes, go ahead"'


MAY_IT = "may each of it that is finished, green and reviewed as its repo asks also land by itself?"


def test_the_list_asks_whether_it_may_land_and_names_the_repos_of_which_nobody_knows_what_deploys(desk):
    desk.world.settings(user=ON + DEPLOYS)
    desk.board.items(EX_1=picked(repo="octocat/notes"), EX_2=picked(repo="octocat/hello"))
    desk.run("tonight", "EX-1", "EX-2")
    desk.run("tonight", "--said", "build these and land what is good")
    assert [(row["key"], row["what"]) for row in desk.board()["asks"]] == [
        ('set "tonight"', f"{MAY_IT} Not known whether a merge deploys anything: octocat/hello")]
    desk.world.settings(user=ON + DEPLOYS + '[repo."octocat/hello"]\ndeploys = {}\n')
    assert [row["what"] for row in desk.board()["asks"]] == [MAY_IT]


@pytest.mark.parametrize("answer, land", [(("--land", "yes"), "yes"), (("--no-land",), "")])
def test_an_answer_ends_the_question_and_a_no_can_become_a_yes(desk, answer, land):
    desk.board.items(EX_1=picked())
    desk.run("tonight", "EX-1")
    desk.run("tonight", "--said", "build it")
    desk.run("tonight", *answer)
    assert desk.board()["asks"] == [] and desk.asked.live()[0]["land"] == land
    desk.run("tonight", "--land", "now it may")
    assert desk.asked.live()[0]["land"] == "now it may"


@pytest.mark.parametrize("name, said, says", [
    ("notes", " ", "the user's own words"), ("other", "build", 'was not shown a set "other"')])
def test_no_set_starts_without_their_words_or_one_they_were_not_shown(desk, name, said, says):
    desk.board.items(EX_1=picked())
    desk.run("notes", "EX-1")
    assert says in desk.run(name, "--said", said)[1]
    assert desk.asked.live() == []


def test_another_session_has_to_show_it_first(desk, monkeypatch):
    desk.board.items(EX_1=picked())
    desk.run("notes", "EX-1")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "another")
    assert "was not shown" in desk.run("notes", "--said", "build")[1]


def test_a_name_that_another_session_took_in_the_meantime_is_not_taken_over(desk):
    desk.board.items(EX_1=picked(), EX_2=picked())
    desk.run("notes", "EX-1")
    desk.board.set("notes", "EX-2")
    assert "goes on already" in desk.run("notes", "--said", "build")[1]
    assert [[*one["items"]] for one in desk.asked.live()] == [["EX-2"]]


def test_one_yes_starts_it_once(desk):
    desk.board.items(EX_1=picked())
    desk.run("notes", "EX-1")
    desk.run("notes", "--said", "build")
    desk.run("notes", "--end")
    assert "was not shown" in desk.run("notes", "--said", "build")[1]


# ---- how far it is, and how it ends

def test_every_set_is_shown_item_by_item(desk):
    desk.board.items(done=["EX-1"], EX_2=picked(title="Write"), EX_3=item(needs_input=True))
    desk.board.set("notes", "EX-1", "EX-2", "EX-3")
    lines, _ = desk.run()
    assert lines[0] == "## notes: 1 of 3 done · 1 waits · on you: EX-3"
    assert table(lines) == [["EX-1", "", "done"], ["EX-2", "Write", "waits: ready to start"],
                            ["EX-3", "t", "you: give your input"]]


def test_what_is_done_keeps_the_name_and_link_it_had_when_the_set_began(desk):
    desk.board.items(EX_1=picked(title="Read faster", url=URL), EX_2=picked())
    desk.run("notes", "EX-1", "EX-2")
    desk.run("notes", "--said", "go")
    desk.board.items(done=["EX-1"], EX_2=picked())
    assert table(desk.run()[0])[0] == [f"[EX-1]({URL})", "Read faster", "done"]


def test_the_user_ends_it_and_what_runs_goes_on(desk):
    desk.board.items(EX_1=picked())
    desk.board.set("notes", "EX-1")
    lines, _ = desk.run("notes", "--end")
    assert lines[0].startswith('"notes" has ended. Nothing more starts or lands for it.')
    assert desk.asked.live() == [] and desk.run()[0][0] == "No set goes on."
    assert 'no set called "notes" goes on' in desk.run("notes", "--end")[1]


def test_it_ends_by_itself_once_every_item_is_over_and_says_so_for_a_week(desk):
    desk.board.set("notes", "EX-1", "EX-2")
    desk.board.items(done=["EX-1"], EX_2=picked())
    assert desk.asked.news(NOW) == {} and len(desk.asked.live()) == 1
    desk.board.items(done=["EX-1"], EX_2=picked(state="landed", done=True, landed=True))
    news = {f"over notes {NOW}": 'the set "notes" is over: all 2 items are done'}
    assert desk.asked.news(NOW) == news and desk.asked.live() == []
    assert desk.asked.news(NOW + 7 * DAY - 1) == news and desk.asked.news(NOW + 7 * DAY) == {}


def test_it_goes_on_while_a_pull_request_of_a_landed_item_is_open(desk):
    desk.board.set("notes", "EX-1")
    desk.board.items(EX_1=picked(state="landed", done=True, landed=True))
    desk.board.prs(hello_8=pr(8, "EX-1", say=FINISHED))
    assert desk.asked.news(NOW) == {} and desk.asked.going(NOW)
    assert table(desk.run()[0])[0][2].startswith("you: ")
    desk.board.prs()
    assert not desk.asked.going(NOW) and "it is done" in str(desk.asked.news(NOW))


def test_one_that_ended_in_the_last_week_is_shown_with_what_became_of_it(desk):
    desk.board.items(EX_1=picked(title="Read faster", url=URL), EX_2=picked(title="Write"))
    for name, item_ in (("notes", "EX-1"), ("more", "EX-2")):
        desk.run(name, item_)
        desk.run(name, "--said", "go on, good night")
    desk.board.items(done=["EX-1"], EX_2=picked(title="Write"))
    desk.asked.news(NOW - 60)
    desk.run("more", "--end")
    lines, _ = desk.run()
    assert [re.sub(r", [\d-]+ [\d:]+$", "", line) for line in lines] == [
        "No set goes on.", "",
        "## more: ended by the user", "", 'build: "go on, good night"', "",
        "| Item | What it is | Now |", "|---|---|---|", "| EX-2 | Write | not done |", "",
        "## notes: it is done", "", 'build: "go on, good night"', "",
        "| Item | What it is | Now |", "|---|---|---|", f"| [EX-1]({URL}) | Read faster | done |"]


def test_after_a_week_it_is_shown_no_more(desk):
    desk.board.set("notes", "EX-1")
    desk.asked.write({"at": NOW - 7 * DAY - 1, "name": "notes", "over": "it is done"})
    assert desk.run()[0] == ["No set goes on."]


def test_an_item_that_is_opened_again_does_not_bring_its_set_back(desk):
    desk.board.set("notes", "EX-1")
    desk.board.items(done=["EX-1"])
    desk.asked.news(NOW)
    desk.board.items(EX_1=picked())
    assert desk.asked.live() == [] and desk.board()["start"]["build"] == []


def test_a_set_that_is_paused_whole_is_not_at_work(desk):
    desk.board.items(done=["EX-1"], EX_2=picked(), EX_3=picked())
    desk.board.set("notes", "EX-1", "EX-2")
    assert desk.asked.going(NOW)
    desk.board.pauses(**{"EX-2": (DAY, "")})
    assert not desk.asked.going(NOW)


def test_while_everything_is_paused_no_set_starts_and_none_is_at_work(desk):
    desk.board.items(EX_1=picked(), EX_2=picked())
    desk.board.set("notes", "EX-1")
    desk.run("more", "EX-2")
    desk.board.store.save(desk.board.store.PAUSE_ALL(), {"set": NOW})
    assert not desk.asked.going(NOW)
    assert "nothing starts or lands now" in desk.run("more", "--said", "go")[1]
    desk.board.store.PAUSE_ALL().unlink()
    assert desk.asked.going(NOW) and desk.run("more", "--said", "go")[1] == ""
