"""The user's files: what a line of them changes, what a mistake in them says, and what holds without them."""

import json

import pytest
from test_dual_review_command import URL, blocking, finding, saved, verdict, world  # noqa: F401


def review(world, *flags):
    """One blocker of the first reviewer that the second confirmed, up to the draft."""
    world.found([finding("A-1")])
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"))
    out = world.call("start", URL, *flags)
    world.decide(**{"A-1": blocking()})
    return out + world.call("finish", world.run)


def old_file(world, text):
    folder = world.root / "home/.claude/dual-review"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "settings.json").write_text(text)


@pytest.fixture
def order(world):
    """order(repo): the names on the list that holds for a repository, as `settings` and `check` see it."""
    def order(repo=""):
        checked = world.call("check", repo).splitlines()[1:]
        return [line.split()[1] for line in checked if line[0].isdigit()]
    return order


@pytest.fixture
def without_codex(world):
    """A computer where Codex is not signed in."""
    world.env["CODEX_BIN"] = str(world.root / "bin/codex")
    (world.root / "bin/codex").write_text("#!/bin/sh\nexit 1\n")
    (world.root / "bin/codex").chmod(0o755)
    return world


# ── what a line changes ──
def test_the_files_set_the_reviewers_the_texts_and_the_folders(world):
    world.settings("""order = ["first", "second"]
label = "[Robot]"
closing = "I read it again myself."
worktrees = "~/checkouts"
[reviewer.first]
tool = "claude"
model = "opus-1"
effort = "low"
[reviewer.second]
tool = "claude"
model = "sonnet-1"
""")
    del world.env["DUAL_REVIEW_WORKTREES"]
    world.found([finding("A-1", "non-blocking")])
    out = world.call("start", URL)
    world.decide(**{"A-1": blocking("non-blocking")})
    world.call("finish", world.run)
    assert "reviewers: first (opus-1/low) and second (sonnet-1), both of one model family, which is weaker evidence than two\n" in out
    assert f"WORKTREE={world.env['HOME']}/checkouts/shop/pr-7-{world.run.name[-15:]}-review\n" in (world.run / "config.env").read_text()
    assert world.posted["comments"][0]["body"] == "[Robot] **[Non-blocking · correctness]** This breaks."
    assert world.posted["body"].endswith("checked against the code.\n> I read it again myself.")


def test_the_file_of_this_account_wins_line_by_line(world):
    world.settings('order = ["sonnet", "opus"]\nlabel = "[All]"\n[reviewer.opus]\nmodel = "opus-1"\neffort = "low"')
    world.settings('order = ["opus", "sonnet"]\n[reviewer.opus]\neffort = "max"', file="account.toml")
    settings = json.loads(world.call("settings").partition("\n")[2])
    assert (settings["order"], settings["label"]) == (["opus", "sonnet"], "[All]")
    assert settings["reviewer"]["opus"] == {"tool": "claude", "model": "opus-1", "effort": "max"}
    assert [file.rpartition("/")[2] for file in settings["files"]] == ["user.toml", "account.toml"]


def test_another_tool_under_a_known_name_starts_from_nothing(world):
    world.settings('[reviewer.codex]\ntool = "claude"\nmodel = "haiku"')
    settings = json.loads(world.call("settings").partition("\n")[2])
    assert settings["reviewer"]["codex"] == {"tool": "claude", "model": "haiku"}, "what spares a Codex account says nothing about Claude"


@pytest.mark.parametrize("repo, names", [
    ("acme/shop", ["sonnet"]), ("Acme/Till", ["sonnet", "opus"]), ("else/where", ["opus", "sonnet"]), ("", ["opus", "sonnet"]),
])
def test_a_repository_can_have_its_own_order(world, order, repo, names):
    """The exact name wins over a pattern, and both over the order for everything, whichever file they are in."""
    world.settings('[repo."acme/shop"]\norder = ["sonnet"]\n[repo."acme/*"]\norder = ["sonnet", "opus"]')
    world.settings('order = ["opus", "sonnet"]', file="account.toml")
    assert order(repo) == names


def test_a_review_goes_by_the_order_of_its_repository(world):
    world.settings('order = ["opus", "sonnet"]\n[repo."acme/*"]\norder = ["sonnet"]')
    world.found()
    assert "ONE REVIEWER: sonnet" in world.call("start", URL)


def test_the_files_can_be_in_another_folder(world, order):
    """So a change can be tried before it counts."""
    elsewhere = world.root / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "user.toml").write_text('version = 1\norder = ["sonnet"]')
    world.env["DUAL_REVIEW_CONFIG"] = str(elsewhere)
    assert order() == ["sonnet"]


def test_the_environment_wins_over_the_files(world):
    world.settings('order = ["opus", "sonnet"]\nruns = "~/elsewhere"')
    world.found()
    world.call("start", URL)
    assert not (world.root / "home/elsewhere").exists() and world.run.is_dir()


def test_an_empty_label_leaves_no_gap(world):
    world.settings('order = ["opus", "sonnet"]\nlabel = ""')
    review(world)
    assert world.posted["comments"][0]["body"].startswith("**[Blocking")


def test_every_command_finds_the_runs_where_the_file_says(world):
    review(world)
    world.settings(f'runs = "{world.env.pop("DUAL_REVIEW_RUNS")}"')
    assert URL in world.call("runs") and world.drafts["7"]["url"] in world.call("drafts")


# ── a mistake ──
@pytest.mark.parametrize("text, complaint", [
    ("label = ", "user.toml: it can't be read"),
    ('lable = "x"', "'lable' is no setting. There are label, closing, runs, worktrees, order"),
    ("label = 3", "label is a text"),
    ('runs = ""', "runs is a text, and not empty"),
    ('order = "opus"', "order is a list of the names of reviewers"),
    ("order = []", "order is a list of the names of reviewers"),
    ('order = ["opus", "opus"]', "order is a list of the names of reviewers, each once"),
    ('order = ["opus", "opsu"]', "the order names opsu, but there is no [reviewer.opsu]"),
    ('[repo."acme/*"]\norder = ["gone"]', "the order names gone, but there is no [reviewer.gone]"),
    ('[repo."acme/*"]\nlabel = "x"', '[repo."acme/*"] has one line, its own order'),
    ('[repo."acme/*"]\norder = ["opus"]\nlabel = "x"', "a line for everything stands above the first [table]"),
    ('[repo.web]\norder = ["opus"]', '[repo."web"]: a repository is written "<owner>/<repo>"'),
    ('[repo."https://github.com/acme/web"]\norder = ["opus"]', 'a repository is written "<owner>/<repo>"'),
    ('[reviewer.opus]\norder = ["opus"]', "a line for everything stands above the first [table]"),
    ('[reviewer.opus]\neffort = "hihg"', "[reviewer.opus] effort: one of none, off, minimal, low, medium, high, xhigh, max, ultra"),
    ('[reviewer.opus]\nmodell = "x"', "[reviewer.opus] modell: no such setting. There are tool, model, effort"),
    ('[reviewer.opus]\ntool = "cloud"', "[reviewer.opus] tool: one of claude, codex, agy, pi"),
    ('[reviewer.codex]\nmin_lines = "300"', "[reviewer.codex] min_lines: it is a number"),
    ('[reviewer.codex]\nfirst_review_only = 1', "[reviewer.codex] first_review_only: it is true or false"),
    ('[reviewer."../x"]\ntool = "claude"', "a name has only small letters, digits, - and _"),
    ('[reviewer.mine]\ntool = "claude"', "[reviewer.mine] needs a tool and a model"),
])
def test_a_mistake_is_named_with_its_place_and_nothing_starts(world, text, complaint):
    world.settings(text)
    assert complaint in world.call("start", URL, rc=1)
    assert not list((world.root / "runs").iterdir())


@pytest.mark.parametrize("name", ["diff", "run", "values"])
def test_a_reviewer_is_not_named_like_a_file_that_stands_beside_its_answers(world, name):
    world.settings(f'order = ["{name}"]\n[reviewer.{name}]\ntool = "claude"\nmodel = "opus"')
    assert "does not begin with the word diff, run or values" in world.call("start", URL, rc=1)


def test_a_file_says_which_version_of_the_settings_it_is(world):
    world.settings('label = "x"', version="")
    assert "it begins with the line `version = 1`" in world.call("settings", rc=1)


def test_a_link_to_nothing_is_not_taken_for_no_settings(world):
    (world.root / "home/.config/dual-review/account.toml").symlink_to(world.root / "gone.toml")
    assert "account.toml: it is a link to" in world.call("settings", rc=1)


# ── without the files ──
@pytest.fixture
def no_files(world):
    (world.root / "home/.config/dual-review/user.toml").unlink()
    return world


def test_without_settings_nobody_sees_the_code_before_the_user_was_asked(no_files):
    out = no_files.call("start", URL, rc=1)
    assert "no list of reviewers for this repository yet" in out and "skill `dual-agent-pr-review:settings`" in out
    assert not list((no_files.root / "runs").glob("*"))


@pytest.mark.parametrize("text", ["", 'closing = "Bye."', '[repo."else/*"]\norder = ["sonnet"]'])
def test_a_file_that_names_no_reviewers_is_no_choice_of_reviewers(world, text):
    world.settings(text)
    assert "no list of reviewers for this repository yet" in world.call("start", URL, rc=1)


def test_a_list_for_the_repository_of_the_pr_is_a_choice(world):
    world.settings('[repo."Acme/*"]\norder = ["sonnet"]')
    world.found()
    out = world.call("check", "acme/shop")
    assert "1. sonnet" in out and "nobody has chosen" not in out
    assert "nobody has chosen a list, so this is the built-in one" in world.call("check", "else/shop")
    assert "ONE REVIEWER: sonnet (sonnet/high), because nobody else can take part\n" in world.call("start", URL)


@pytest.mark.parametrize("named, line", [
    ("opus", "ONE REVIEWER: opus (opus/medium), because nobody else can take part\n"), ("sonnet,opus", "reviewers: sonnet (sonnet/high) and opus (opus/medium), both of one"),
])
def test_without_a_list_only_those_whom_the_user_names_see_the_code(no_files, named, line):
    """Codex could work, and is on the built-in list, which nobody chose."""
    no_files.pull(additions=299)
    no_files.found()
    out = no_files.call("start", URL, "--reviewers", named)
    assert line in out and "takes over" not in out and "only those they named take part" in out


def test_naming_nobody_is_no_choice(no_files):
    assert "no list of reviewers for this repository yet" in no_files.call("start", URL, "--reviewers", "", rc=1)


def test_with_nobody_to_ask_the_built_in_list_holds_and_the_report_says_so(no_files, without_codex):
    out = review(no_files, "--defaults")
    assert "there is no list of the user's yet, so the built-in one held" in out and "reviewers: opus (opus/medium) and sonnet (sonnet/high)" in out
    assert "not used: codex: 2 changed lines, and it reads PRs from 300" in no_files.ledger


def test_the_settings_from_before_the_list_still_hold(no_files):
    old_file(no_files, '{"peer": "sonnet", "claude_model": "opus-1", "claude_effort": "low", "sonnet_effort": "max", "closing": "Bye."}')
    out = review(no_files)
    assert "reviewers: opus (opus-1/low) and sonnet (sonnet/max)" in out
    assert no_files.posted["body"].endswith("\n> Bye.")


@pytest.mark.parametrize("peer, order", [("codex", ["opus", "codex", "sonnet"]), ("agy", ["opus", "agy", "sonnet"]), ("sonnet", ["opus", "sonnet"])])
def test_the_peer_that_was_named_before_reads_every_pr_and_sonnet_is_behind_it(no_files, peer, order):
    settings = json.loads(no_files.call("settings", DUAL_REVIEW_PEER=peer).partition("\n")[2])
    assert settings["order"] == order
    assert settings["reviewer"][peer]["min_lines"] == 0 and settings["reviewer"][peer]["first_review_only"] is False


def test_the_peer_of_the_environment_wins_over_the_old_file(no_files):
    old_file(no_files, '{"peer": "agy"}')
    assert json.loads(no_files.call("settings", DUAL_REVIEW_PEER="codex").partition("\n")[2])["order"] == ["opus", "codex", "sonnet"]


def test_a_peer_that_does_not_exist_is_named_with_its_place(no_files):
    assert "DUAL_REVIEW_PEER: the peer is codex, agy or sonnet, not 'gemini'" in no_files.call("settings", rc=1, DUAL_REVIEW_PEER="gemini")


def test_the_new_files_end_the_old_settings(world):
    old_file(world, '{"claude_model": "opus-1", "closing": "Bye."}')
    settings = json.loads(world.call("settings", DUAL_REVIEW_PEER="agy").partition("\n")[2])
    assert (settings["order"], settings["closing"], settings["reviewer"]["opus"]["model"]) == (["opus", "sonnet"], "", "opus")


@pytest.mark.parametrize("text", ['{"label": ', '["label"]', '{"label": null}', '{"lable": "x"}'])
def test_an_old_file_that_would_be_misread_is_refused(no_files, text):
    old_file(no_files, text)
    assert "settings.json: " in no_files.call("start", URL, rc=1)
