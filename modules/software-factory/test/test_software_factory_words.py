"""words.py: what `software-factory words <step>` prints, in which order, and what it leaves out.

The factory's own texts are invented here, but for the last tests. The parts are folders that the user could write."""
import re
from types import SimpleNamespace

import pytest

HELLO = "octocat/hello"
PULL = "https://github.com/octocat/hello/pull/7"
TRACKER = """contract = 1
about = "Tickets"
[read]
run = ["python3", "read.py"]
gives = ["items", "signals"]
key = '[A-Z][A-Z0-9]*-\\d+'
closes = "Fixes {key}"
"""
CHAT = 'contract = 1\nabout = "A chat"\n[read]\nrun = ["python3", "read.py"]\ngives = ["signals", "reviews"]\n'
ONLY_FACTS = 'contract = 1\nabout = "What holds in our repos"\n'
USER = """version = 1
[groups]
personal = ["octocat/*"]
work = ["example/*"]
[on]
parts = ["tickets"]
"""
TICKET = {"title": "drop empty lines", "url": "https://tracker.example/EX-12", "part": "tickets", "status": "Todo",
          "needs": [], "blocked_by": [], "prs": [], "trusted": True, "done": False, "needs_input": False,
          "groomed": True, "picked": True}


@pytest.fixture
def f(load, world, monkeypatch, tmp_path, capsys):
    """`part(name, toml, **words)` writes a part, `mine(name, step, text)` the user's own words and `ours(step, text)` a
    text of the factory; `items(EX_12={…})` is what the last read gave; `show(step, …)` is what the command prints."""
    settings, words, store = load("settings"), load("words"), load("store")
    shipped, steps = words.OURS, tmp_path / "steps"
    steps.mkdir()
    monkeypatch.setattr(words, "OURS", steps)

    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def part(name, toml, repos="", **texts):
        folder = world.config / "parts" / name
        write(folder / "part.toml", toml)
        write(folder / "repos.toml", repos)
        for step, text in texts.items():
            write(folder / "words" / f"{step}.md", text)

    def github(pull=None, marker=None, branch="main"):
        world.answers({"data": {"repository": {"defaultBranchRef": branch and {"name": branch}, "marker": marker,
                                               **({"pullRequest": pull} if pull else {})}}}, "repository(owner:")

    def show(*args, repo=HELLO):
        words.main([*args, *(["--repo", repo] if repo else [])])
        return capsys.readouterr().out.removesuffix("\n")

    def items(**tickets):
        store.save(store.ITEMS(), {**load("items").BEFORE, "done": ["EX-5"], "tickets": {
            key.replace("_", "-"): {**TICKET, **over} for key, over in tickets.items()}})

    world.settings(user=USER)
    part("tickets", TRACKER)
    return SimpleNamespace(words=words, settings=settings, ship=load("ship"), world=world, shipped=shipped, part=part,
                           store=store, github=github, items=items, show=show,
                           ours=lambda step, text: write(steps / f"{step}.md", text),
                           mine=lambda name, step, text: write(world.config / "words" / name / f"{step}.md", text))


def headings(text):
    return re.findall(r"^==== (.*) ====$", text, re.M)


def under(text, heading):
    """The lines below the heading that starts so."""
    return re.search(rf"^==== {re.escape(heading)}[^\n]* ====\n(.*?)(?=\n\n====|\n\nThe words for|\Z)", text,
                     re.M | re.S)[1]


# --- the order, and who wrote what

def test_everything_in_its_order(f):
    f.github()
    f.items(EX_12={})
    f.world.settings(user=USER + """[repo."octocat/hello"]
ask = "chat"
""", account='version = 1\n[on]\nparts = ["ours", "chat", "tickets"]\n')
    f.part("tickets", TRACKER, ask="tickets say", check="x")
    f.part("chat", CHAT, ask="chat says")
    f.part("ours", ONLY_FACTS, repos='[repo."octocat/*"]\nreview = "big"\n', ask="ours say")
    f.ours("ask", "# ask: we say\n\n<!-- last -->\n\n## The very end\n")
    everywhere, group = f.mine("all", "ask", "always say please"), f.mine("personal", "ask", "never on Friday")
    f.mine("work", "ask", "not here")
    said = f.show("ask", "--item", "EX-12")
    parts = f.world.config / "parts"
    assert headings(said) == [
        "EX-12 drop empty lines", "Without asking the user", HELLO,
        f"Words of the factory: {f.words.OURS / 'ask.md'}",
        f"Words of the part tickets: {parts / 'tickets/words/ask.md'}",
        f"Words of the part chat: {parts / 'chat/words/ask.md'}",
        f"Words of the part ours: {parts / 'ours/words/ask.md'}",
        f"Words of the user, for every repo: {everywhere}",
        f"Words of the user, for personal (octocat/*): {group}"]
    texts = ["# ask: we say", "tickets say", "chat says", "ours say", "always say please", "never on Friday"]
    assert [said.index(text) for text in texts] == sorted(said.index(text) for text in texts)
    assert "Where two of them differ, the later ones win." in said and "not here" not in said
    assert said.endswith("never on Friday\n\n## The very end") and "last -->" not in said


def test_words_of_a_part_that_has_nothing_to_do_with_it_stay_out(f):
    """Another tracker's, a chat's where nobody is asked, those of a part about other repos, and of one that is off."""
    f.github()
    f.items(EX_12={})
    f.world.settings(user=USER.replace('["tickets"]', '["tickets", "issues", "chat", "theirs"]'))
    f.part("tickets", TRACKER, note="right")
    f.part("issues", TRACKER, note="wrong")
    f.part("chat", CHAT, note="wrong")
    f.part("theirs", ONLY_FACTS, repos='[repo."example/*"]\nreview = "big"\n', note="wrong")
    f.part("spare", TRACKER, note="wrong")
    said = f.show("note", "--item", "EX-12")
    assert "right" in said and "wrong" not in said


def test_the_part_whose_live_check_covers_the_repo_has_its_say(f):
    f.github()
    f.world.settings(user=USER.replace('["tickets"]', '["deploys"]') + f'[repo."{HELLO}"]\nlive = "deploys"\n')
    f.part("deploys", ONLY_FACTS, live="look at the board")
    assert "look at the board" in f.show("live")
    assert "look at the board" not in f.show("live", repo="octocat/notes")


def test_without_an_item_every_tracker_has_its_say(f):
    """For an item that is created only now, or a pull request without one."""
    f.github()
    f.part("tickets", TRACKER, file="create it so")
    assert "create it so" in f.show("file")


def test_the_words_of_two_groups_with_the_same_repo_are_both_there(f):
    f.github()
    f.world.settings(user=USER.replace('work = ["example/*"]', 'work = ["example/*", "octocat/hello"]'))
    f.mine("personal", "build", "one")
    f.mine("work", "build", "two")
    assert {"one", "two"} <= set(f.show("build").splitlines())
    assert "two" not in f.show("build", repo="octocat/notes").splitlines()


def test_a_text_that_cannot_be_read_is_an_error_and_not_left_out(f):
    f.github()
    f.mine("all", "build", "x").write_bytes(b"\xff\xfe")
    with pytest.raises(f.ship.Fail, match=r"words/all/build.md can't be read"):
        f.show("build")


# --- the item or the pull request

def test_what_is_known_of_an_item(f):
    f.github()
    needs = [{"key": "EX-9", "state": "open"}, {"key": "EX-10", "state": "open"}]
    f.items(EX_12={"needs": needs, "blocked_by": ["EX-9", "EX-10"], "prs": [PULL], "picked": False})
    assert under(f.show("start", "--item", "EX-12"), "EX-12 drop empty lines").splitlines() == [
        "https://tracker.example/EX-12 · Todo · needs input", "Waits for: EX-9, EX-10", f"Its pull requests: {PULL}",
        "`closes`, the line of a pull request that finishes it: Fixes EX-12",
        "Read all of it before you act on it: software-factory words read --repo octocat/hello --item EX-12"]


def test_a_sub_item_holds_up_an_item_only_until_it_has_a_pull_request(f):
    f.github()
    f.items(EX_12={"needs": [{"key": "EX-9", "state": "open", "sub": True}], "blocked_by": ["EX-9"]})
    assert "Waits for: EX-9" in f.show("check", "--item", "EX-12")
    f.store.save(f.store.WATCH(), {"hello#7": {"tickets": ["EX-12"]}})
    assert "Waits for" not in f.show("check", "--item", "EX-12")


def test_the_step_that_reads_an_item_does_not_send_to_itself(f):
    f.github()
    f.items(EX_12={})
    assert "software-factory words read" not in f.show("read", "--item", "EX-12")


@pytest.mark.parametrize("trusted", [True, False])
def test_an_item_by_somebody_who_may_not_decide_says_so(f, trusted):
    f.github()
    f.items(EX_12={"trusted": trusted})
    assert ("may not decide here" in f.show("build", "--item", "EX-12")) != trusted


def test_an_item_that_no_read_has_listed_gets_the_words_of_the_part_that_writes_such_keys(f):
    """One that was created a minute ago, or lies in the backlog."""
    f.github()
    f.world.settings(user=USER.replace('["tickets"]', '["tickets", "files"]'))
    f.part("tickets", TRACKER, read="ask the tracker")
    files = TRACKER.replace("[A-Z][A-Z0-9]*-", "DOC").replace('closes = "Fixes {key}"\n', "")
    f.part("files", files, read="open the file")
    one, other = f.show("read", "--item", "EX-99"), f.show("read", "--item", "DOC018")
    assert under(one, "EX-99").splitlines() == ["No read of a tracker has listed it.",
                                                "`closes`, the line of a pull request that finishes it: Fixes EX-99"]
    assert "ask the tracker" in one and "open the file" not in one
    assert "open the file" in other and "ask the tracker" not in other and "Closes DOC018" in other


def test_an_ask_without_an_item_has_nothing_to_read(f):
    """Its key, a few words with dashes, is one that no tracker writes."""
    f.github()
    f.part("tickets", TRACKER, build="see the tracker")
    said = f.show("build", "--item", "dark-mode")
    assert under(said, "dark-mode").splitlines() == [
        "No read of a tracker has listed it.",
        "When it is an ask without an item, its brief holds all there is to read."]
    assert "see the tracker" not in said


@pytest.mark.parametrize("step", ["file", "groom"])
def test_the_steps_that_look_for_such_an_ask_have_the_words_of_every_tracker(f, step):
    f.github()
    f.world.settings(user=USER.replace('["tickets"]', '["tickets", "files"]'))
    f.part("tickets", TRACKER, **{step: "search the tracker"})
    f.part("files", TRACKER.replace("[A-Z][A-Z0-9]*-", "DOC"), **{step: "search the files"})
    said = f.show(step, "--item", "dark-mode")
    assert "search the tracker" in said and "search the files" in said and "`closes`" not in said


def test_the_key_of_an_ask_that_is_over_can_be_used_again(f):
    f.github()
    f.items(EX_12={})
    f.world.run("items", "done", "dark-mode")
    assert "No read of a tracker has listed it." in under(f.show("build", "--item", "dark-mode"), "dark-mode")


def test_an_item_that_is_over(f):
    f.github()
    f.items(EX_12={})
    assert "Its tracker calls it done or dropped." in under(f.show("close", "--item", "EX-5"), "EX-5")


def test_an_issue_may_be_named_without_its_owner(f):
    f.github()
    f.items(**{"octocat/hello#12": {"title": "say hello"}})
    assert "octocat/hello#12 say hello" in headings(f.show("build", "--item", "hello#12"))


@pytest.mark.parametrize("over, state", [({"isDraft": True}, "draft"), ({"state": "MERGED"}, "merged"),
                                         ({"author": None}, "by @ghost · open")])
def test_a_pull_request_without_an_item(f, over, state):
    f.github({"title": "Say\nhello", "state": "OPEN", "isDraft": False, "author": {"login": "mona"}, **over})
    said = under(f.show("ready", "--pr", PULL), "Say hello")
    assert said.startswith(f"{PULL} · by @") and said.endswith(state)
    assert "pullRequest(number:7)" in f.world.asked()[0] and "`closes`" not in said


@pytest.mark.parametrize("url", ["https://github.com/octocat/notes/pull/7", "hello#7", f"{PULL}/files"])
def test_a_pull_request_of_another_repo_is_refused(f, url):
    with pytest.raises(f.ship.Fail, match="is no pull request of octocat/hello"):
        f.show("build", "--pr", url)


# --- what may go without asking, and mistakes

RULE = '[[alone]]\ndo = "{}"\nrepos = ["octocat/*"]\nsaid = "{}"\n'


@pytest.mark.parametrize("step, do", [("build", "repair"), ("ask", "ask"), ("file", "file"),
                                      ("review-others", "review-others")])
def test_a_rule_stands_at_its_step_in_the_users_words(f, step, do):
    f.github()
    f.world.settings(user=USER + RULE.format(do, "go on, but not on Friday"))
    said = under(f.show(step), "Without asking")
    assert said.startswith("The main session may ") and '- "go on, but not on Friday"' in said
    assert under(f.show(step, repo="example/app"), "Without asking").startswith("Nothing: the main session needs ")


def test_every_rule_for_a_step_is_there_with_its_files_and_none_for_another_step(f):
    f.github()
    f.world.settings(user=USER + RULE.format("land", "docs may land") + 'only = ["docs/", "README.md"]\n'
                     + RULE.format("land", "all may land") + RULE.format("file", "file what you find"))
    assert under(f.show("land"), "Without asking").splitlines()[1:] == [
        '- "docs may land", only when nothing but docs/, README.md changes', '- "all may land"']


def test_a_rule_that_lets_it_land_is_not_in_use_yet(f):
    f.github()
    f.world.settings(user=USER + RULE.format("land", "docs may land"))
    assert under(f.show("land"), "Without asking").startswith("Nothing yet, also where these words of the user allow")


def test_a_step_that_no_rule_is_about_does_not_speak_of_it(f):
    f.github()
    assert "Without asking the user" not in headings(f.show("note"))


@pytest.mark.parametrize("mistake, says", [
    ("leaf = []\n", "there is no setting `leaf`"),
    ('[repo."octocat/hello"]\nstart_ci = "run"\n', "start_ci"),
    ('[[alone]]\ndo = "fly"\nrepos = ["octocat/hello"]\nsaid = "x"\n', "fly"),
])
def test_with_a_mistake_about_the_repo_nothing_goes_alone(f, mistake, says):
    f.github()
    f.world.settings(user=USER.replace("[on]\n", "[on]\n" + mistake) if mistake.startswith("leaf")
                     else USER + RULE.format("land", "land it") + mistake)
    said = f.show("land")
    assert says in under(said, "Mistakes in the user's settings")
    assert under(said, "Without asking").startswith("Nothing")


def test_a_part_that_is_missing_is_such_a_mistake_and_one_about_another_repo_is_none(f):
    f.github()
    rule = RULE.format("land", "land it")
    f.world.settings(user=USER + rule + '[[alone]]\ndo = "fly"\nrepos = ["example/app"]\nsaid = "x"\n')
    said = f.show("land")
    assert "land it" in said and "Mistakes" not in said
    f.world.settings(user=USER.replace('["tickets"]', '["tickets", "gone"]') + rule)
    said = f.show("land")
    assert "land it" not in said and "there is no part gone" in said


# --- what holds in the repo

FACTS = USER + """[part.tickets]
team = "EX"
[part.chat]
channel = "C0EXAMPLE"
[repo."octocat/hello"]
review = "big"
ask = "slack"
must_run = ["test"]
"""


def test_the_facts_that_the_words_name_and_the_settings_of_the_parts_that_speak(f):
    f.github(branch="trunk")
    f.world.settings(user=FACTS)
    f.ours("open", "add `start_ci`, see `closes`")
    f.part("tickets", TRACKER, open="see `must_run`")
    f.mine("all", "open", "and `deploys`")
    assert under(f.show("open"), HELLO).splitlines() == [
        "Default branch: trunk", 'must_run = ["test"]', "start_ci: not set", "deploys: not set",
        '[part.tickets] team = "EX"']
    f.ours("check", "`review`")
    assert under(f.show("check"), HELLO).splitlines() == ["Default branch: trunk", 'review = "big"']


def test_what_the_repo_itself_says_it_deploys_counts(f):
    f.github(marker={"text": "the public blog\n"})
    f.ours("land", "mind `deploys`")
    assert "the public blog" in under(f.show("land"), HELLO)


def test_a_repo_without_a_commit(f):
    f.github(branch=None)
    assert "Default branch: none" in under(f.show("build"), HELLO)


def test_the_steps_that_are_off_are_named_and_the_step_itself_first_of_all(f):
    f.github()
    ask = '[repo."*/*"]\nask = "slack"\n'
    f.world.settings(user=USER + ask + '[steps]\npersonal = {off = ["pick", "groom"]}\n')
    f.ours("groom", "study it")
    said = f.show("groom")
    assert said.startswith("The step `groom` is off in octocat/hello: it counts as done.") and "study it" in said
    assert "Steps that are off here and count as done: groom, pick" in under(said, HELLO)
    assert not f.show("build").startswith("The step")
    assert "are off here" not in f.show("build", repo="example/app")


def test_nobody_is_asked_for_a_review_where_no_setting_says_whom(f):
    f.github()
    f.world.settings(user=USER + '[repo."example/*"]\nask = "slack"\n')
    f.ours("ask", "ask people")
    assert f.show("ask").startswith("The step `ask` is off in octocat/hello: it counts as done.")
    assert not f.show("ask", repo="example/app").startswith("The step")


def test_off_is_what_the_settings_say_for_the_repo(f):
    f.world.settings(user=USER + '[steps]\npersonal = {off = ["pick"]}\n')
    setup = f.settings.load()
    assert f.words.off("pick", HELLO, setup) and not f.words.off("groom", HELLO, setup)
    assert not f.words.off("pick", "example/app", setup)


def test_when_github_cannot_be_read_nothing_is_printed(f):
    f.world.answers("", "repository(owner:", err="no such host", rc=1)
    with pytest.raises(f.ship.Fail, match="GitHub could not be read"):
        f.show("build")


# --- the lines that a worker answers

def test_the_boxes_of_all_three_steps_are_numbered_at_the_last_one(f):
    f.github()
    f.ours("build", "- [ ] run the tests\n  of what you changed\n- [x] no box\nsee - [ ] neither")
    f.ours("open", "nothing to answer")
    f.ours("check", "- [ ] **It was reviewed,** where `review`\n  asks for it.\n"
                    "- [ ] **Each thread has its answer.** So do\n\n<!-- last -->\n\n## Your last message")
    f.mine("personal", "open", "- [ ] add the label")
    f.mine("all", "ready", "- [ ] not a worker's")
    said = f.show("check")
    assert under(said, "Answer each of these").splitlines() == [
        "1. run the tests of what you changed · build, the factory",
        "2. add the label · open, the user, for personal (octocat/*)",
        "3. It was reviewed · check, the factory", "4. Each thread has its answer · check, the factory",
        "", "## Your last message"]
    assert "Answer each of these" not in f.show("build")


# --- without a repo

def test_the_standing_words_of_the_user_need_no_repo_and_github_is_not_asked(f):
    f.world.settings(user=USER + 'groups = ["work"]\n')
    f.part("tickets", TRACKER, always="tickets are in English")
    f.mine("all", "always", "be short")
    f.mine("work", "always", "ship before noon")
    f.mine("personal", "always", "a group that is off")
    said = f.show("always", repo=None)
    assert [line for line in said.splitlines() if line and not line.startswith("====")] == [
        "tickets are in English", "be short", "ship before noon"]
    assert "Words of the user, for work (example/*)" in said and f.world.asked() == []


def test_nobody_has_standing_words(f):
    assert f.show("always", repo=None) == "Nobody has written words for `always`: go on without."


def test_a_text_that_is_no_step_of_the_settings_needs_no_repo(f):
    f.ours("attack", "find out why it is wrong")
    assert f.show("attack", repo=None).endswith("find out why it is wrong")


@pytest.mark.parametrize("args, says", [
    (["build"], "say in which repo"),
    (["always", "--item", "EX-12"], "say in which repo"),
    (["always", "--pr", PULL], "say in which repo"),
    (["bulid", "--repo", HELLO], "there is no step 'bulid', only always, ask"),
    (["build", "--repo", "hello"], "hello is not the name of a repo"),
    (["build", "--repo", "octocat/*"], "octocat/* is not the name of a repo")])
def test_a_call_that_cannot_be_right_is_refused(f, args, says):
    with pytest.raises(f.ship.Fail, match=re.escape(says)):
        f.show(*args, repo=None)


def test_an_item_and_a_pull_request_are_two_ways_to_say_it(f):
    with pytest.raises(SystemExit):
        f.show("build", "--item", "EX-12", "--pr", PULL)


# --- with the texts and the parts that ship

@pytest.fixture
def real(f, monkeypatch):
    """The steps and the parts as they are in the plugin."""
    monkeypatch.setattr(f.words, "OURS", f.shipped)
    f.world.settings(user="""version = 1
[groups]
personal = ["octocat/*"]
[on]
parts = ["linear", "slack"]
[part.linear]
team = "EX"
[part.slack]
channel = "C0EXAMPLE"
[repo."octocat/hello"]
ask = "slack"
""")
    f.github()
    f.items(EX_12={"part": "linear"})
    return f


def test_every_step_prints_and_shows_what_its_text_says_stands_above(real, load):
    seen = set()
    for step in load("table").STEPS:
        said = real.show(step, "--item", "EX-12")
        assert "last -->" not in said
        above = said.partition("The words for this step follow.")[0]
        for name in re.findall(r"`(\w+)`[^`.;]{0,12}\babove\b", said):   # "the form that `closes` has above"
            assert re.search(rf"^`?{name}\b", above, re.M), step
            seen.add(name)
    assert seen


def test_a_worker_gets_the_list_of_its_answers_and_the_form_of_its_last_message(real):
    said = real.show("check", "--item", "EX-12")
    boxes = (real.words.OURS / "check.md").read_text().count("\n- [ ] ")
    lines = [line for line in said.splitlines() if re.match(r"\d+\. .* · check, the factory$", line)]
    assert len(lines) == boxes > 0
    assert said.index("Answer each of these") < said.index("## Your last message")


def test_the_parts_that_ship_speak_with_their_settings(real):
    assert '[part.slack] channel = "C0EXAMPLE"' in real.show("ask", "--item", "EX-12")
    assert '[part.linear] team = "EX"' in real.show("file")
