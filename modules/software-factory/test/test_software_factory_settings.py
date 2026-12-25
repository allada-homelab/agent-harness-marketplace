"""The two settings files, what the user's parts and words add, what holds for one repo, and the text that explains
every setting."""
import datetime
import os
import re
from pathlib import Path

import pytest

USER = """version = 1
[groups]
personal = ["octocat/*"]
work = ["example/*"]
[on]
groups = ["personal"]
leave = ["(my-bot)", "octocat/notes"]
[repo."octocat/hello"]
review = "big"
"""


@pytest.fixture
def read(load, world):
    """read(user=…, account=…): writes the two files and loads them."""
    def files(**text):
        world.settings(**text)
        return load("settings").load()
    return files


@pytest.fixture
def facts(load):
    return load("facts")


@pytest.fixture
def missing():
    """What parts.py says about the parts that are on: a list for a test to fill."""
    return []


@pytest.fixture
def table(load, missing):
    with pytest.MonkeyPatch.context() as patch:   # undone before `load` puts other modules' names back
        patch.setattr(load("parts"), "wrong", lambda settings: missing)
        yield load("table")


@pytest.fixture
def part(world):
    """part("my-deploys", **{"repos.toml": …}): a part of the user's own, with these files."""
    def make(name, **files):
        folder = world.config / "parts" / name
        folder.mkdir(parents=True)
        for file, text in {"part.toml": 'contract = 1\nabout = "Deploys of the blog"\n', **files}.items():
            (folder / file).write_text(text)
        return folder
    return make


@pytest.fixture
def words(world):
    """words("all/check.md"): a file with the user's own words. Returns its path."""
    def write(name):
        path = world.config / "words" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("- [ ] update the changelog\n")
        return path
    return write


def said(settings):
    return [m.text for m in settings.mistakes]


# ---- the two files

def test_no_files_are_no_mistake_and_every_repo_counts(read, facts):
    mine = read()
    assert (mine.groups, mine.on, mine.leave, mine.hide, mine.patterns()) == ({}, (), (), (), ())
    assert (mine.mistakes, facts.mistakes(mine)) == ((), [])


def test_the_account_wins_line_by_line(read):
    mine = read(user=USER, account="""version = 1
[groups]
work = ["example/app"]
[on]
leave = []
hide = ["(noisy-bot)"]
""")
    assert mine.groups == {"personal": ("octocat/*",), "work": ("example/app",)}
    assert (mine.on, mine.leave, mine.hide, mine.mistakes) == (("personal",), (), ("(noisy-bot)",), ())


def test_a_group_can_be_asked_for_though_it_is_not_on(read):
    mine = read(user=USER)
    assert (mine.patterns(), mine.patterns("work")) == (("octocat/*",), ("example/*",))


def test_without_a_line_that_says_which_all_groups_are_on(read):
    mine = read(user='version = 1\n[groups]\npersonal = ["octocat/*"]\nwork = ["example/*", "octocat/*"]')
    assert mine.on == ("personal", "work")
    assert mine.patterns() == ("octocat/*", "example/*")


@pytest.mark.parametrize("line, place, names", [
    ('speed = 3', "user.toml", "`speed`"),
    ('clones = ["code/*"]', "user.toml", '`clones = ["code/*"]`'),
    ('clones = ["~/code/"]', "user.toml", '`clones = ["~/code/"]`'),
    ('clones = ["~/*/hello"]', "user.toml", '`clones = ["~/*/hello"]`'),
    ('clones = []', "user.toml", "`clones = []`"),
    ('[steps]\nwork = {}', "user.toml, [steps]", "`work = {}`"),
    ('[steps]\nwork = {off = ["pick"], on = []}', "user.toml, [steps]", "`work = "),
    ('[steps]\nwork = {off = ["build"]}', "user.toml, [steps]", '`work = {off = ["build"]}`'),
    ('[steps]\nplay = {off = ["pick"]}', "user.toml, [steps]", "there is no play, only work"),
    ('[on]\nparts = "slack"', "user.toml, [on]", '`parts = "slack"`'),
    ('[on]\nparts = ["../slack"]', "user.toml, [on]", '`parts = ["../slack"]`'),
    ('[part]\nslack = "C0EXAMPLE"', "user.toml", '[part."slack"]'),
    ('[alone]\ndo = "land"', "user.toml", "`alone`"),
    ('on = "personal"', "user.toml", "`on`"),
    ('groups = ["octocat/*"]', "user.toml", "`groups`"),
    ('[[repo]]\nreview = "big"', "user.toml", "`repo`"),
    ('[on]\nleaev = ["octocat/notes"]', "user.toml, [on]", "`leaev`"),
    ('[on]\nleave = "octocat/notes"', "user.toml, [on]", '`leave = "octocat/notes"`'),
    ('[on]\nhide = [""]', "user.toml, [on]", '`hide = [""]`'),
    ('[on]\nhide = ["octocat/no/tes"]', "user.toml, [on]", '`hide = ["octocat/no/tes"]`'),
    ('[on]\ngroups = []', "user.toml, [on]", "`groups = []`"),
    ('[on]\ngroups = ["persnal"]', "user.toml, [on]", '`groups = ["persnal"]`'),
    ('[groups]\nplay = "octocat/*"', "user.toml, [groups]", '`play = "octocat/*"`'),
    ('[groups]\nplay = ["octocat"]', "user.toml, [groups]", '`play = ["octocat"]`'),
    ('[groups]\nplay = []', "user.toml, [groups]", "`play = []`"),
    ('[repo.hello]\nreview = "big"', "user.toml", '[repo."hello"]'),
    ('[repo]\nreview = "big"', "user.toml", '[repo."review"]'),
])
def test_a_mistake_is_said_once_with_its_place_and_costs_only_its_line(read, facts, line, place, names):
    good = 'version = 1\n[groups]\nwork = ["example/*"]\n[on]\nhide = ["(noisy-bot)"]'
    mine = read(user=f"version = 1\n{line}", account=good)
    (mistake,) = mine.mistakes
    assert mistake.text.startswith(f"{place}: ") and names in mistake.text
    assert mistake.repos is None
    assert (mine.groups, mine.on, mine.leave, mine.hide) == ({"work": ("example/*",)}, ("work",), (), ("(noisy-bot)",))
    assert facts.mistakes(mine) == []


def test_a_wrong_line_of_the_account_leaves_the_line_for_every_computer(read):
    mine = read(user=USER, account="""version = 1
[on]
groups = ["persnal"]
leave = "x"
[groups]
personal = "octocat/hello"
""")
    assert len(mine.mistakes) == 3
    assert (mine.on, mine.leave) == (("personal",), ("(my-bot)", "octocat/notes"))
    assert mine.groups["personal"] == ("octocat/*",)


def test_a_group_that_cannot_be_read_is_one_mistake_not_two(read):
    mine = read(user='version = 1\n[groups]\npersonal = "octocat/*"\n[on]\ngroups = ["personal"]')
    assert len(mine.mistakes) == 1 and "[groups]" in mine.mistakes[0].text
    assert mine.patterns() == ()   # every repo: a mistake never makes the list look empty


def not_toml(path):
    path.write_text('version = 1\n[on]\nhide = ["(noisy-bot)"]\n[repo.example/app]\n')


def not_text(path):
    path.write_bytes(b'version = 1\n# \xff\n')


def not_allowed(path):
    path.write_text('version = 1\n[on]\nhide = ["(noisy-bot)"]')
    path.chmod(0)


def a_link_to_nothing(path):
    path.symlink_to(path.parent / "gone.toml")


@pytest.mark.parametrize("broken, why", [
    (not_toml, "line 4"), (not_text, "utf-8"), (Path.mkdir, "directory"), (a_link_to_nothing, "gone.toml"),
    pytest.param(not_allowed, "denied", marks=pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file"))])
def test_nothing_in_an_unreadable_file_counts_and_the_other_file_does(read, world, broken, why):
    broken(world.config / "account.toml")
    mine = read(user=USER)
    (mistake,) = mine.mistakes
    assert mistake.text.startswith("account.toml ") and why in mistake.text.lower()
    assert mistake.repos is None
    assert (list(mine.groups), mine.on, mine.hide) == (["personal", "work"], ("personal",), ())


def test_a_settings_folder_that_is_a_link_to_nothing_is_said(read, world, monkeypatch):
    link = world.tmp / "linked"
    link.symlink_to(world.tmp / "gone")
    monkeypatch.setenv("SOFTWARE_FACTORY_CONFIG", str(link))
    assert [text.split()[0] for text in said(read())] == ["user.toml", "account.toml"]


@pytest.mark.parametrize("line, says", [
    ("version = 2", "newer factory"), ("version = 0", "`version = 1`"), ('version = "1"', "`version = 1`"),
    ("version = true", "`version = 1`"), ("", "`version = 1`")])
def test_a_wrong_version_is_one_mistake_and_the_rest_still_counts(read, line, says):
    mine = read(user=USER.replace("version = 1", line))
    (mistake,) = mine.mistakes
    assert mistake.text.startswith("user.toml") and says in mistake.text and mistake.repos is None
    assert mine.on == ("personal",)


def test_the_files_are_found_in_the_home_folder(load, world, monkeypatch):
    monkeypatch.delenv("SOFTWARE_FACTORY_CONFIG")
    folder = world.tmp / ".config/software-factory"
    folder.mkdir(parents=True)
    (folder / "user.toml").write_text(USER)
    assert load("settings").load().on == ("personal",)


# ---- where the clones are, what is left out, what each part has to know

def test_the_folders_with_clones(read, world):
    mine = read(user='version = 1\nclones = ["~/code/*", "/srv/hello"]')
    assert mine.clones == (f"{world.tmp}/code/*", "/srv/hello")
    assert read(account='version = 1\nclones = ["~/work/*"]').clones == (f"{world.tmp}/work/*",)


def test_the_parts_that_are_on(read):
    assert read(user='version = 1\n[on]\nparts = ["slack", "linear", "slack"]').parts == ("slack", "linear")
    assert read(account='version = 1\n[on]\nparts = []').parts == ()


def test_a_part_gets_what_both_files_say_to_it_and_the_account_wins(read):
    mine = read(user='version = 1\n[part.slack]\nchannel = "C0EXAMPLE"\ndays = 7\n[part.linear]\nteam = "EX"',
                account='version = 1\n[part.slack]\nchannel = "C1EXAMPLE"')
    assert mine.part == {"slack": {"channel": "C1EXAMPLE", "days": 7}, "linear": {"team": "EX"}}
    assert mine.mistakes == ()


def test_a_step_is_left_out_when_one_group_of_the_repo_says_so(read):
    mine = read(user="""version = 1
[groups]
personal = ["octocat/*"]
notes = ["octocat/notes"]
work = ["example/*"]
[steps]
personal = {off = ["ask", "pick"]}
notes = {off = ["groom", "pick"]}
work = {off = ["tell"]}
""", account='version = 1\n[steps]\nwork = {off = []}')
    assert mine.off("octocat/notes") == ("groom", "pick", "ask")
    assert (mine.off("octocat/hello"), mine.off("example/app"), mine.off("mona/notes")) == (("pick", "ask"), (), ())


# ---- what may happen without asking

RULE = """
[[alone]]
do = "land"
repos = ["octocat/*"]
only = ["docs/"]
said = "docs merge once they are green"
"""


def test_the_rules_of_both_files_count(read):
    mine = read(user=f"version = 1\n{RULE}", account="""version = 1
[[alone]]
do = "file"
repos = ["example/*"]
said = "file what you find"
[[alone]]
do = "land"
repos = ["example/app"]
said = "this one may go"
""")
    assert mine.mistakes == ()
    assert mine.alone == (("land", ("octocat/*",), ("docs/",), "docs merge once they are green", "user.toml", 1),
                          ("file", ("example/*",), (), "file what you find", "account.toml", 1),
                          ("land", ("example/app",), (), "this one may go", "account.toml", 2))


@pytest.mark.parametrize("line, wrong, names, about", [
    ('only = ["docs/"]', 'onyl = ["docs/"]', "there is no setting `onyl`", ("octocat/*",)),
    ('only = ["docs/"]', "only = []", "`only = []`", ("octocat/*",)),
    ('only = ["docs/"]', 'only = ["/docs"]', '`only = ["/docs"]`', ("octocat/*",)),
    ('only = ["docs/"]', 'only = ["docs/*"]', '`only = ["docs/*"]`', ("octocat/*",)),
    ('do = "land"', 'do = "merge"', '`do = "merge"`', ("octocat/*",)),
    ('do = "land"', "", "it has no `do`", ("octocat/*",)),
    ('do = "land"', 'do = "file"', "`only` goes with", ("octocat/*",)),
    ('said = "docs merge once they are green"', "", "it has no `said`", ("octocat/*",)),
    ('said = "docs merge once they are green"', 'said = " "', '`said = " "`', ("octocat/*",)),
    ('repos = ["octocat/*"]', 'repos = ["octocat"]', '`repos = ["octocat"]`', None),
    ('repos = ["octocat/*"]', "", "it has no `repos`", None)])
def test_one_mistake_costs_the_whole_rule_and_the_others_count(read, line, wrong, names, about):
    mine = read(user=f"version = 1\n{RULE}{RULE.replace(line, wrong)}")
    (mistake,) = mine.mistakes
    assert mistake.text.startswith("user.toml, [[alone]] rule 2 does not count") and names in mistake.text
    assert mistake.repos == about
    assert [rule.n for rule in mine.alone] == [1]


# ---- the parts there are, and what they say about repos

def test_the_users_own_part_takes_the_place_of_one_of_the_plugin(load, world, part):
    folders = load("settings").part_folders
    assert {"linear", "slack"} <= set(folders()) and folders()["slack"].parent.name == "parts"
    own = part("slack")
    assert (folders()["slack"], folders()["linear"].is_relative_to(world.config)) == (own, False)


def test_a_part_that_is_a_link_to_nothing_does_not_bring_the_plugins_back(read, load, world):
    (world.config / "parts").mkdir()
    (world.config / "parts/slack").symlink_to(world.tmp / "gone")
    assert load("settings").part_folders()["slack"] == world.config / "parts/slack"
    assert read(user='version = 1\n[on]\nparts = ["slack"]').mistakes == ()   # parts.py says it, once


def test_what_a_part_says_about_a_repo_counts_while_it_is_on_and_yours_wins(read, facts, part):
    part("day-job", **{"repos.toml": '[repo."example/app"]\nreview = "each"\nmust_run = ["test"]\nowed_by = 3'})
    on = 'version = 1\n[on]\nparts = ["day-job"]\n[repo."example/*"]\nreview = "big"'
    mine = read(user=on)
    app = facts.of("example/app", mine)
    assert (app["review"], app["must_run"], mine.mistakes) == ("big", ["test"], ())
    (mistake,) = facts.mistakes(mine)
    assert mistake.text.startswith('parts/day-job/repos.toml, [repo."example/app"]: `owed_by = 3`')
    assert app["wrong"] == [mistake.text]
    assert facts.of("example/app", read(user=on.replace('["day-job"]', "[]")))["must_run"] == []


@pytest.mark.parametrize("text, says", [
    ('[[alone]]\ndo = "land"\nrepos = ["*/*"]\nsaid = "all of it"', "`alone` does not belong there"),
    ('[on]\nhide = ["octocat/*"]', "`[on]` does not belong there"),
    ('version = 1', "`version` does not belong there"),
    ('[repo.app]\nreview = "big"', '[repo."app"] is about no repo'),
    ('[repo.example/app]', "can't be read")])
def test_a_part_can_say_nothing_but_facts_about_repos(read, part, text, says):
    part("day-job", **{"repos.toml": text})
    mine = read(user='version = 1\n[on]\nparts = ["day-job"]')
    (mistake,) = mine.mistakes
    assert mistake.text.startswith("parts/day-job/repos.toml") and says in mistake.text and mistake.repos is None
    assert (mine.alone, mine.hide) == ((), ())


# ---- the user's own words

def test_the_words_of_a_group_and_those_for_every_repo_are_found(read, words):
    check, always = words("personal/check.md"), words("all/always.md")
    for name in (".DS_Store", "check.md.before"):   # the second is what the settings skill keeps for "undo that"
        (check.parent / name).write_text("")
    mine = read(user=USER)
    assert (mine.words, mine.mistakes) == ({("personal", "check"): check, ("all", "always"): always}, ())


@pytest.mark.parametrize("name, says", [
    ("persnal/check.md", "<name> is all or personal or work"), ("all/chekc.md", "<step> is one of read, groom"),
    ("all/check.txt", "<step>.md"), ("check.md", "words/<name>/<step>.md")])
def test_words_that_no_step_would_read_are_a_mistake(read, words, name, says):
    words(name)
    mine = read(user=USER)
    (mistake,) = mine.mistakes
    assert mistake.text.startswith("words/") and "is read at no step" in mistake.text and says in mistake.text
    assert (mine.words, mistake.repos) == ({}, None)


@pytest.mark.parametrize("link", ["words", "words/all", "words/all/check.md"])
def test_words_behind_a_link_to_nothing_are_a_mistake(read, world, link):
    path = world.config / link
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(world.tmp / "gone")
    assert said(read()) == [f"{link} can't be read: it is a link to {world.tmp}/gone, which is not there"]


def test_words_in_a_linked_folder_are_found(read, world):
    real = world.tmp / "dotfiles"
    real.mkdir()
    (real / "land.md").write_text("Say which site it changes.")
    (world.config / "words").mkdir()
    (world.config / "words/all").symlink_to(real)
    assert list(read().words) == [("all", "land")]


# ---- repos and patterns

@pytest.mark.parametrize("repo, patterns, fit", [
    ("octocat/hello", ["octocat/hello"], True),
    ("OctoCat/Hello", ["octocat/hello"], True),
    ("octocat/hello", ["Octocat/*"], True),
    ("octocat/hello", ["octocat/he*"], True),
    ("octocat/hello", ["*/*"], True),
    ("octocat/hello", ["example/app", "octocat/notes"], False),
    ("octocat/hello-world", ["octocat/hello"], False),
    ("octocat2/hello", ["octocat/*"], False),
    ("octocat/hello", ["(my-bot)"], False),
    ("octocat/hello", [], False)])
def test_fits(load, repo, patterns, fit):
    assert load("settings").fits(repo, patterns) is fit


@pytest.mark.parametrize("patterns, search", [
    (["octocat/*", "example/app"], "org:octocat repo:example/app"),
    (["octocat/blog-*", "octocat/*"], "org:octocat"),   # GitHub can't search for the start of a name
    (["octocat/*", "*/*"], ""),
    ([], "")])
def test_scope(load, patterns, search):
    assert load("settings").scope(patterns) == search


# ---- what holds for one repo

DEFAULTS = {"must_run": [], "start_ci": None, "approved_by": "github", "owed_by": None, "person_checks": {},
            "not_ci": {}, "before_merge": None, "bots": {}, "no_reply": [], "review": "off", "ask": "off",
            "deploys": {}, "shared": [], "live": None, "wrong": []}


def test_a_repo_without_settings_has_the_defaults(read, facts):
    assert facts.of("octocat/hello", read()) == DEFAULTS


def test_every_fact_is_read(read, facts, part):
    part("my-deploys")
    mine = read(user="""version = 1
[repo."octocat/hello"]
must_run = ["test"]
start_ci = "label:run the checks"
approved_by = "label:owner-approved"
owed_by = "owners"
person_checks = {"UI Review" = "accept the new screenshots"}
not_ci = {"plan/" = "read the failed plan"}
before_merge = {when = "plan/", unless = "apply", say = "apply, then merge"}
bots = {"reviewer" = {by = "hubot", starts = "<!-- reviewer", call = "@reviewer"}, "other" = {by = "hubot"}}
no_reply = ["hubot"]
review = "each"
ask = "slack"
deploys = {"site/" = "the public blog"}
shared = ["CHANGELOG.md", "docs/index.md"]
live = "my-deploys"
""")
    assert facts.of("octocat/hello", mine) == {
        "must_run": ["test"], "start_ci": "label:run the checks", "approved_by": "label:owner-approved",
        "owed_by": "owners", "person_checks": {"UI Review": "accept the new screenshots"},
        "not_ci": {"plan/": "read the failed plan"},
        "before_merge": {"when": "plan/", "unless": "apply", "say": "apply, then merge"},
        "bots": {"reviewer": {"by": "hubot", "starts": "<!-- reviewer", "call": "@reviewer"}, "other": {"by": "hubot"}},
        "no_reply": ["hubot"], "review": "each", "ask": "slack", "deploys": {"site/": "the public blog"},
        "shared": ["CHANGELOG.md", "docs/index.md"], "live": "my-deploys", "wrong": []}


def test_an_exact_name_wins_over_a_pattern_and_the_account_over_both(read, facts):
    mine = read(user="""version = 1
[repo."Octocat/Hello"]
review = "each"
[repo."octocat/*"]
review = "big"
must_run = ["test"]
no_reply = ["hubot"]
[repo."example/*"]
must_run = ["other"]
""", account='version = 1\n[repo."octocat/*"]\nmust_run = []')
    hello, notes = facts.of("octocat/hello", mine), facts.of("octocat/notes", mine)
    assert (hello["review"], notes["review"]) == ("each", "big")
    assert (hello["must_run"], hello["no_reply"]) == ([], ["hubot"])


def test_what_a_merge_deploys(read, facts):
    mine = read(user="""version = 1
[repo."octocat/blog"]
deploys = "the public blog"
[repo."octocat/ops"]
deploys = {"a/" = "A"}
""")
    assert facts.of("octocat/blog", mine)["deploys"] == {"": "the public blog"}
    assert facts.of("octocat/ops", mine)["deploys"] == {"a/": "A"}


@pytest.mark.parametrize("marker, what", [
    ("the shop\r\nask mona first\n", "the shop"), ("\n  the shop\n", "the shop"), ("", "something")])
def test_the_repos_own_file_counts_whatever_a_table_says(read, facts, marker, what):
    mine = read(user='version = 1\n[repo."octocat/ops"]\ndeploys = {}')
    assert facts.of("octocat/ops", mine, marker)["deploys"] == {"": what}


@pytest.mark.parametrize("line", [
    'must_rnu = ["test"]',
    'bots = ["hubot"]', 'bots = {"reviewer" = "hubot"}', 'bots = {"reviewer" = {call = "@reviewer"}}',
    'bots = {"reviewer" = {by = "@hubot"}}', 'bots = {"reviewer" = {by = "hubot", start = "x"}}',
    'shared = "index.md"', 'shared = ["docs/"]', 'shared = ["*.md"]', 'shared = ["/index.md"]',
    'ask = "slak"', "ask = true", 'live = "my-deploys"', 'live = "off"',
    'must_run = "test"', 'must_run = ["test", 3]', 'must_run = [""]',
    'start_ci = "run-ci"', 'start_ci = "label:"', "start_ci = true",
    'approved_by = "check:owners"', 'approved_by = "label: "',
    "owed_by = 3", 'owed_by = ""',
    'person_checks = ["UI Review"]', 'person_checks = {"UI Review" = true}',
    'not_ci = {"" = "read it"}', 'not_ci = "plan/"',
    'before_merge = "apply"', 'before_merge = {when = "plan/", say = "apply"}',
    'before_merge = {when = "plan/", unless = "apply", say = "apply", then = "merge"}',
    'before_merge = {when = "", unless = "apply", say = "apply"}',
    'no_reply = "hubot"', 'no_reply = ["@hubot"]',
    'review = "huge"', "review = true",
    "deploys = true", 'deploys = ""', 'deploys = ["site/"]', 'deploys = {"site/" = 1}',
    'deploys = {"site/**" = "the blog"}', 'deploys = {"/site/" = "the blog"}', 'deploys = {"./site/" = "the blog"}'])
def test_a_wrong_fact_is_said_once_for_its_repos_and_the_weaker_line_holds(read, facts, line):
    mine = read(user=f'version = 1\n[repo."octocat/*"]\n{line}\n[repo."octocat/hello"]\nowed_by = "owners"')
    (mistake,) = facts.mistakes(mine)
    assert mistake.text.startswith('user.toml, [repo."octocat/*"]: ') and line.split(" = ")[0] in mistake.text
    assert mistake.repos == ("octocat/*",)
    assert mine.mistakes == ()
    assert facts.of("octocat/hello", mine) == {**DEFAULTS, "owed_by": "owners", "wrong": [mistake.text]}
    assert facts.of("example/app", mine) == DEFAULTS


def test_a_wrong_line_of_the_account_leaves_the_fact_for_every_computer(read, facts):
    mine = read(user='version = 1\n[repo."octocat/hello"]\nmust_run = ["test"]',
                account='version = 1\n[repo."octocat/hello"]\nmust_run = "test"')
    hello = facts.of("octocat/hello", mine)
    assert hello["must_run"] == ["test"] and len(hello["wrong"]) == 1


# ---- the table

def test_every_example_can_be_pasted_and_changes_something(read, facts, table, part):
    part("my-deploys")
    for setting in table.SETTINGS[1:]:
        mine = read(user=USER, account=f"version = 1\n{setting.example}\n")
        assert (mine.mistakes, facts.mistakes(mine)) == ((), []), setting.name
        assert [line for line in mine.lines if line[0] == "account.toml"][1:] or mine.tables[-1][1] or mine.alone, (
            setting.name)
    assert table.SETTINGS[0].example == "version = 1"


def test_the_readers_know_what_the_table_declares_and_nothing_else(load, facts, table):
    names = [setting.name for setting in table.SETTINGS]
    assert names[:9] == ["version", "clones", "[groups] <name>", "[on] groups", "[on] parts", "[on] leave", "[on] hide",
                         "[steps] <name>", "[part.*] <name>"]
    assert names[9:13] == [f"[[alone]] {name}" for name in load("settings").Rule._fields[:4]]
    assert names[13:] == [f"[repo.*] {name}" for name in facts.FIELDS]
    assert list(facts.FIELDS) == [name for name in DEFAULTS if name != "wrong"]


def test_something_goes_by_each_setting_of_a_repo(facts, table):
    scripts = Path(table.__file__).parent.glob("*.py")
    code = "\n".join(path.read_text() for path in scripts if path.name != "table.py")
    assert [name for name in facts.FIELDS if f'["{name}"]' not in code] == []


@pytest.mark.parametrize("value", [
    None, True, 0, 1.5, "", " ", [], {}, [[]], [{}], {"": ""}, {"a": []}, datetime.date(2026, 12, 24)])
def test_any_value_a_file_can_hold_gets_a_yes_or_a_no(table, value):
    for setting in table.SETTINGS:
        assert setting.ok(value) in (True, False), setting.name
        assert table.toml(value)


def test_each_setting_says_what_its_change_lets_through(table):
    silent = {setting.name for setting in table.SETTINGS if not setting.loosens}
    assert silent == {"version", "clones", "[repo.*] start_ci", "[repo.*] person_checks"}
    hide = next(setting for setting in table.SETTINGS if setting.name == "[on] hide")
    assert hide.loosens.startswith("Add an entry") and "disappear" in hide.loosens


def block(text, name):
    """The part of the text about one setting."""
    return re.search(rf"^{re.escape(name)}\n(.*?)\n\n", text, re.S | re.M)[1]


def test_the_text_explains_each_setting_and_where_both_files_belong(read, table, world):
    text = table.text(read())
    for setting in (*table.SETTINGS, table.WORDS):
        part = block(text, setting.name)
        for piece in (setting.about, setting.values, setting.loosens, *setting.example.splitlines()):
            assert piece in part, (setting.name, piece)
        assert "Now: not set" in part
    assert 'Default: "github"' in block(text, "[repo.*] approved_by")
    assert f"user.toml: {world.config}/user.toml (not there yet)" in text
    assert f"account.toml: {world.config}/account.toml (not there yet)" in text


def test_the_text_shows_todays_values_and_their_files(read, table, world):
    real = world.tmp / "dotfiles.toml"
    real.write_text("""version = 1
[on]
leave = []
[repo."octocat/hello"]
must_run = ["lint"]
[repo."octocat/*"]
must_run = ["test"]
""")
    (world.config / "account.toml").symlink_to(real)
    text = table.text(read(user=USER))
    assert block(text, "version").endswith(
        "Now: version = 1   user.toml\n       version = 1   account.toml")
    assert block(text, "[groups] <name>").endswith(
        'Now: personal = ["octocat/*"]   user.toml\n       work = ["example/*"]   user.toml')
    assert block(text, "[on] leave").endswith(
        'Now: leave = ["(my-bot)", "octocat/notes"]   user.toml\n       leave = []   account.toml')
    assert block(text, "[repo.*] must_run").endswith(
        'Now: [repo."octocat/*"] must_run = ["test"]   account.toml\n'
        '       [repo."octocat/hello"] must_run = ["lint"]   account.toml')
    for shown in (text, table.text(read(user=USER), "octocat/hello")):   # once: a longer print is cut for Claude
        assert f"account.toml: {world.config}/account.toml, a link to {real}\n" in shown + "\n"
        assert shown.count(str(real)) == 1
    assert "Mistakes" not in text


def test_the_text_names_the_mistakes(read, facts, table):
    mine = read(user='version = 1\n[on]\nleaev = []\n[repo."octocat/*"]\nreview = "huge"')
    text = table.text(mine)
    assert f"- {mine.mistakes[0].text}" in text and f"- {facts.mistakes(mine)[0].text}" in text
    assert "Now: not set" in block(text, "[repo.*] review")


def test_the_text_for_one_repo(read, table, world):
    mine = read(user=USER + """deploys = {"site/" = "the public blog"}
[repo."octocat/*"]
review = "each"
must_run = ["test"]
""", account="""version = 1
[on]
hide = ["octocat/he*"]
[repo."octocat/hello"]
no_reply = "hubot"
""")
    lines = table.text(mine, "octocat/hello").splitlines()
    assert lines[:7] == ["octocat/hello", "Groups: personal (on)", "On the list: no, [on] hide names it",
                         "Left alone: no", "Steps left out: none", "Your own words: none",
                         "Without asking you: nothing"]
    assert 'must_run = ["test"]   user.toml, [repo."octocat/*"]' in lines
    assert 'review = "big"   user.toml, [repo."octocat/hello"]' in lines
    assert 'deploys = {"site/" = "the public blog"}   user.toml, [repo."octocat/hello"]' in lines
    assert 'approved_by = "github"   the default' in lines
    assert {"start_ci: not set", "no_reply: not set"} <= set(lines)
    assert any('no_reply = "hubot"' in line for line in lines if line.startswith("- account.toml"))
    assert f"user.toml: {world.config}/user.toml" in lines


@pytest.mark.parametrize("repo, says", [
    ("octocat/notes", ["Groups: personal (on)", "On the list: yes", "Left alone: yes, [on] leave names it"]),
    ("example/app", ["Groups: work (off)", "On the list: no, it is in no group that is on", "Left alone: no"]),
    ("mona/notes", ["Groups: none", "On the list: no, it is in no group that is on", "Left alone: no"])])
def test_the_text_for_one_repo_says_whether_it_is_on_the_list(read, table, repo, says):
    assert table.text(read(user=USER), repo).splitlines()[1:4] == says


def test_without_groups_every_repo_is_on_the_list(read, table):
    assert table.text(read(), "octocat/hello").splitlines()[1:3] == ["Groups: none", "On the list: yes"]


@pytest.mark.parametrize("word", ["hello", "octocat/*", "https://github.com/octocat/hello"])
def test_what_is_no_repo_gets_a_sentence_not_defaults(read, table, word):
    text = table.text(read(), word)
    assert text == f"{word} is not the name of a repo: write owner/name, such as octocat/hello"


def test_the_text_shows_the_rules_the_words_and_the_parts(read, table, world, part, words):
    folder = part("my-deploys", **{"repos.toml": '[repo."octocat/blog"]\nlive = "my-deploys"'})
    check = words("personal/check.md")
    (world.tmp / "bare").mkdir()
    (world.config / "parts/bare").symlink_to(world.tmp / "bare")
    text = table.text(read(user=USER + RULE, account="""version = 1
[on]
parts = ["my-deploys"]
[part.slack]
channel = "C0EXAMPLE"
"""))
    assert block(text, "[[alone]] only").endswith('Now: only = ["docs/"]   rule 1 of user.toml')
    assert block(text, "[part.*] <name>").endswith('Now: [part.slack] channel = "C0EXAMPLE"   account.toml')
    assert block(text, "[repo.*] live").endswith(
        'Now: [repo."octocat/blog"] live = "my-deploys"   parts/my-deploys/repos.toml')
    assert f"parts/my-deploys/repos.toml: {folder}/repos.toml" in text.splitlines()
    assert f"  Now: {check}\n" in block(text, "words/<name>/<step>.md")
    assert all(f"\n    {step}: {what}\n" in text for step, what in table.STEPS.items())
    assert f"- my-deploys (on): Deploys of the blog. Its folder: {folder}\n" in text
    assert f"- bare (off): it doesn't say what it does. Its folder: {world.config}/parts/bare, a link to" in text
    assert "- slack (off): " in text


def test_the_text_for_one_repo_says_what_is_left_out_and_what_goes_without_asking(read, table, words):
    words("personal/check.md"), words("work/check.md"), words("all/land.md")
    lines = table.text(read(user=f"""{USER}[steps]
personal = {{off = ["pick"]}}
{RULE}
[[alone]]
do = "repair"
repos = ["octocat/hello"]
said = "you may mend that one"
[[alone]]
do = "file"
repos = ["example/*"]
said = "file what you find"
"""), "octocat/hello").splitlines()
    assert lines[4:9] == [
        "Steps left out: pick", "Your own words: all/land.md, personal/check.md",
        "Not in use yet, so it still asks you: land, when nothing but docs/ changes, because you said "
        '"docs merge once they are green"   rule 1 of user.toml',
        'Without asking you: repair, because you said "you may mend that one"   rule 2 of user.toml',
        "must_run: not set"]


def test_a_rule_that_lets_it_land_alone_leaves_nothing_that_goes_without_asking(read, table):
    assert "Without asking you: nothing" in table.text(read(user=USER + RULE), "octocat/hello").splitlines()


def test_a_mistake_about_another_repo_is_not_in_the_text_for_this_one(read, table, load, missing):
    missing.append(load("settings").Mistake("the part day-job is not there", None))
    mine = read(user=f"version = 1\n{RULE.replace('only', 'onyl')}")
    assert "`onyl`" in table.text(mine) and "`onyl`" in table.text(mine, "octocat/hello")
    text = table.text(mine, "example/app")
    assert "`onyl`" not in text and "- the part day-job is not there" in text
