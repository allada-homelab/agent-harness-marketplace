"""The two settings files, what holds for one repo, and the text that explains every setting."""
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
def table(load):
    return load("table")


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
    ('[steps]\npersonal = {}', "user.toml", "`steps`"),
    ('clones = ["code/*"]', "user.toml", "`clones`"),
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
            "not_ci": {}, "before_merge": None, "no_reply": [], "review": "off", "deploys": {}, "wrong": []}


def test_a_repo_without_settings_has_the_defaults(read, facts):
    assert facts.of("octocat/hello", read()) == DEFAULTS


def test_every_fact_is_read(read, facts):
    mine = read(user="""version = 1
[repo."octocat/hello"]
must_run = ["test"]
start_ci = "label:run the checks"
approved_by = "label:owner-approved"
owed_by = "owners"
person_checks = {"UI Review" = "accept the new screenshots"}
not_ci = {"plan/" = "read the failed plan"}
before_merge = {when = "plan/", unless = "apply", say = "apply, then merge"}
no_reply = ["hubot"]
review = "each"
deploys = {"site/" = "the public blog"}
""")
    assert facts.of("octocat/hello", mine) == {
        "must_run": ["test"], "start_ci": "label:run the checks", "approved_by": "label:owner-approved",
        "owed_by": "owners", "person_checks": {"UI Review": "accept the new screenshots"},
        "not_ci": {"plan/": "read the failed plan"},
        "before_merge": {"when": "plan/", "unless": "apply", "say": "apply, then merge"}, "no_reply": ["hubot"],
        "review": "each", "deploys": {"site/": "the public blog"}, "wrong": []}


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
    'must_rnu = ["test"]', 'bots = {}', 'shared = ["index.md"]',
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

def test_every_example_can_be_pasted_and_changes_something(read, facts, table):
    for setting in table.SETTINGS[1:]:
        mine = read(user=USER, account=f"version = 1\n{setting.example}\n")
        assert (mine.mistakes, facts.mistakes(mine)) == ((), []), setting.name
        assert [line for line in mine.lines if line[0] == "account.toml"][1:] or mine.tables[1][1], setting.name
    assert table.SETTINGS[0].example == "version = 1"


def test_the_readers_know_what_the_table_declares_and_nothing_else(facts, table):
    names = [setting.name for setting in table.SETTINGS]
    assert names[:5] == ["version", "[groups] <name>", "[on] groups", "[on] leave", "[on] hide"]
    assert names[5:] == [f"[repo.*] {name}" for name in facts.FIELDS]
    assert list(facts.FIELDS) == [name for name in DEFAULTS if name != "wrong"]


@pytest.mark.parametrize("value", [
    None, True, 0, 1.5, "", " ", [], {}, [[]], [{}], {"": ""}, {"a": []}, datetime.date(2026, 12, 24)])
def test_any_value_a_file_can_hold_gets_a_yes_or_a_no(table, value):
    for setting in table.SETTINGS:
        assert setting.ok(value) in (True, False), setting.name
        assert table.toml(value)


def test_each_setting_says_what_its_change_lets_through(table):
    silent = {setting.name for setting in table.SETTINGS if not setting.loosens}
    assert silent == {"version", "[repo.*] start_ci", "[repo.*] person_checks"}
    hide = next(setting for setting in table.SETTINGS if setting.name == "[on] hide")
    assert hide.loosens.startswith("Add an entry") and "disappear" in hide.loosens


def block(text, name):
    """The part of the text about one setting."""
    return re.search(rf"^{re.escape(name)}\n(.*?)\n\n", text, re.S | re.M)[1]


def test_the_text_explains_each_setting_and_where_both_files_belong(read, table, world):
    text = table.text(read())
    for setting in table.SETTINGS:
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
        f"Now: version = 1   user.toml\n       version = 1   account.toml, a link to {real}")
    assert block(text, "[groups] <name>").endswith(
        'Now: personal = ["octocat/*"]   user.toml\n       work = ["example/*"]   user.toml')
    assert block(text, "[on] leave").endswith(
        f'Now: leave = ["(my-bot)", "octocat/notes"]   user.toml\n       leave = []   account.toml, a link to {real}')
    assert block(text, "[repo.*] must_run").endswith(
        f'Now: [repo."octocat/*"] must_run = ["test"]   account.toml, a link to {real}\n'
        f'       [repo."octocat/hello"] must_run = ["lint"]   account.toml, a link to {real}')
    assert f"account.toml: {world.config}/account.toml, a link to {real}\n" in text + "\n"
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
    assert lines[:3] == ["octocat/hello", "Groups: personal (on)", "On the list: no, [on] hide names it"]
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
