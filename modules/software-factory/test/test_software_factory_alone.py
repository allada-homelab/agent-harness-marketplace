"""What may happen without asking. The pull requests come from `rows.build`, as they do for whoever asks."""
import pytest

DOCS = """[[alone]]
do = "land"
repos = ["octocat/*"]
only = ["docs/", "README.md"]
said = "changes to the docs merge once they are green"
"""
ALL = """[[alone]]
do = "land"
repos = ["octocat/*"]
said = "green ones of mine may merge"
"""
REPAIR = """[[alone]]
do = "repair"
repos = ["octocat/*"]
said = "you may mend my PRs"
"""


@pytest.fixture
def factory(load, world, pr, monkeypatch):
    """may("land", rules, paths=[…], **what else is so about the PR): the sentence, or ""."""
    missing, names = [], ("alone", "facts", "rows", "settings", "store", "parts")
    alone, facts, rows, settings, store, parts = map(load, names)
    monkeypatch.setattr(parts, "wrong", lambda settings: missing)

    def may(do, rules, *others, sessions={}, number=7, **over):
        world.settings(user=f"version = 1\n{rules}")
        mine = settings.load()
        one = pr(number, **over)
        found = [each for row in rows.build([one, *others], mine, sessions, world.now) for each in row.prs
                 if each["url"] == one["url"]]
        assert found, "the list doesn't show it"
        return alone.may(do, found[0], mine, facts.of(one["repo"], mine, one["marker"]))

    may.missing, may.load, may.facts, may.alone, may.store = missing, settings.load, facts, alone, store
    return may


def test_nothing_happens_without_a_rule_for_it(factory):
    assert factory("land", "") == ""
    assert factory("land", REPAIR) == ""
    assert factory("land", ALL, repo="example/app") == ""


def test_the_users_own_sentence_is_the_answer(factory):
    assert factory("land", ALL) == "green ones of mine may merge"
    assert factory("land", DOCS + ALL, paths=["docs/a.md"]) == "changes to the docs merge once they are green"
    assert factory("land", DOCS + ALL, paths=["docs/a.md", "hello.py"]) == "green ones of mine may merge"


def test_a_repo_without_any_checks_is_no_reason_to_wait(factory):
    assert factory("land", ALL, commits={"nodes": [{"commit": {"statusCheckRollup": None}}]})


# ---- which pull requests wait for a yes whatever a rule says

def test_one_that_the_user_put_aside_waits(factory, world):
    factory.store.save(factory.store.PAUSES(), {"octocat/hello#7": {"until": world.now + 60, "note": "", "set": 1}})
    factory.store.USER().write_text("## Focus order\n\n- hello#8 [hold]\n")
    assert [factory("land", ALL, number=n) for n in (7, 8)] == ["", ""]
    assert factory("land", ALL, number=9)


@pytest.mark.parametrize("over", [
    {"isDraft": True},
    {"body": "Says hello.\n\nAsks: in French too?"},
    {"body": "- **Asks:** in French too?"},
    {"baseRefName": "next"},
    {"marker": "the public blog\n"},
    {"reviewDecision": "REVIEW_REQUIRED"},
    {"mergeable": "CONFLICTING"},
    {"pushed": "2026-12-24T15:40:00Z"},
    {"paths": None},
    {"paths": []},
], ids=lambda over: "-".join(f"{k}={v!r}"[:40] for k, v in over.items()))
def test_these_wait_for_a_yes_whatever_a_rule_says(factory, over):
    assert factory("land", ALL)
    assert factory("land", ALL, **over) == ""


def test_one_whose_session_is_at_work_waits(factory):
    link = "session_01Example"
    assert factory("land", ALL, session=link)
    assert factory("land", ALL, session=link, sessions={link: {"name": "hello", "busy": True, "here": False}}) == ""


def test_one_that_brings_another_waits(factory, pr):
    below = pr(8, shas=["b8" * 20])
    assert factory("land", ALL, below)
    assert factory("land", ALL, below, shas=["b8" * 20, "a7" * 20]) == ""


def test_one_that_lacks_your_own_review_waits(factory):
    assert factory("land", f'{ALL}[repo."octocat/*"]\nreview = "each"') == ""


def test_what_you_leave_alone_waits(factory):
    assert factory("land", f'[on]\nleave = ["Octo Cat"]\n{ALL}') == ""


def test_an_approval_that_says_more_than_yes_waits_for_you_to_read_it(factory):
    assert factory("land", ALL, reviewDecision="APPROVED")
    assert factory("land", ALL, reviewDecision="APPROVED", approval=['@mona: "Fine, but rename it first"']) == ""


@pytest.mark.parametrize("path", [
    "software-factory/user.toml", "account.toml", "x/repos.toml", "x/part.toml", ".agents/deploys-on-merge",
    "home/.config/software-factory/words/all/check.md", "modules/software-factory/parts/linear/read.py"])
def test_a_change_to_what_the_factory_itself_goes_by_waits(factory, path):
    assert factory("land", ALL, paths=["hello.py", path]) == ""


@pytest.mark.parametrize("link, to, path", [
    ("words/all/check.md", "mine/before.md", "mine/before.md"),
    ("words", "mine", "mine/all/check.md"),
    ("parts/blog/words/open.md", "mine/open.md", "mine/open.md"),
    ("parts/blog", "mine", "mine/lib/read.py")])
def test_so_does_one_to_a_file_that_a_link_leads_to(factory, world, link, to, path):
    real, place = world.tmp / "dotfiles" / to, world.config / link
    real.parent.mkdir(parents=True, exist_ok=True)
    real.write_text("Say hello.") if to.endswith(".md") else (real / "all").mkdir(parents=True)
    place.parent.mkdir(parents=True, exist_ok=True)
    place.symlink_to(real)
    assert factory("land", ALL, paths=["mine.md"])
    assert factory("land", ALL, paths=[path]) == ""


# ---- a rule that is kept to some files

@pytest.mark.parametrize("paths, covered", [
    (["docs/a.md", "docs/x/b.md", "README.md"], True),
    (["docs/a.md", "hello.py"], False),
    (["docs2/a.md"], False),
    (["x/docs/a.md"], False),
    (["README.md.py"], False)])
def test_only_means_every_changed_file(factory, paths, covered):
    assert bool(factory("land", DOCS, paths=paths)) is covered


@pytest.mark.parametrize("path", [
    "docs/hooks/say.py", "docs/.githooks/pre-push", "docs/.husky/pre-commit", "docs/hooks.json",
    "docs/.pre-commit-config.yaml", "docs/lefthook.yml", "docs/CODEOWNERS", "docs/.mcp.json", "docs/.codex/config.toml",
    "docs/.claude/settings.json", "docs/.claude/settings.local.json", "docs/claude-settings.yaml",
    ".github/workflows/test.yml", ".circleci/config.yml", ".claude/approvals.yml", ".claude/agents/reviewer.md"])
def test_what_runs_or_permits_goes_only_with_a_rule_for_the_whole_repo(factory, path):
    rule = DOCS.replace('"README.md"', '".github/", ".circleci/", ".claude/"')
    assert factory("land", rule, paths=["docs/a.md"]) and factory("land", ALL, paths=[path])
    assert factory("land", rule, paths=[path]) == ""


def hook(world, name):
    """What GitHub answers when it is asked whether an agent's plugin lies beside a folder `hooks/`."""
    world.answers({"data": {"p0": {"baseRepository": {"f0": name and {"oid": "1"}, "f1": None}}}}, "hooks.json")


@pytest.mark.parametrize("path", ["docs/hooks/useThing.ts", "docs/hooks/form/useForm.jsx", "docs/hooks/Name.vue"])
def test_product_code_in_a_folder_called_hooks_is_no_hook(factory, world, path):
    hook(world, None)
    assert factory("land", DOCS, paths=[path])


@pytest.mark.parametrize("path, name", [
    ("docs/hooks/pane.tsx", "docs/hooks/hooks.json"), ("docs/.claude/hooks/stop.ts", None),
    ("docs/.codex/hooks/stop.js", None), ("docs/hooks/useThing.ts", False)],
    ids=["in a plugin", "of Claude Code", "of Codex", "GitHub does not answer"])
def test_but_that_of_an_agent_is_one(factory, world, path, name):
    if name is not False:
        hook(world, name)
    assert factory("land", ALL, paths=[path])
    assert factory("land", DOCS, paths=[path]) == ""


# ---- repair, and what is about no pull request

def test_repair_is_for_what_needs_mending_while_nobody_is_at_work(factory):
    broken = {"mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY"}
    assert factory("repair", REPAIR, **broken) == "you may mend my PRs"
    assert factory("repair", REPAIR) == ""   # nothing to mend
    assert factory("repair", REPAIR, **broken, pushed="2026-12-24T15:40:00Z") == ""
    assert factory("repair", f'[on]\nleave = ["Octo Cat"]\n{REPAIR}', **broken) == ""


@pytest.mark.parametrize("over", [
    {"comments": [{"author": {"__typename": "User", "login": "mona"}, "body": "Why?", "createdAt": "2026-12-24"}]},
    {"reviewThreads": {"pageInfo": {"hasNextPage": False}, "nodes": [
        {"isResolved": False, "isOutdated": False,
         "comments": {"nodes": [{"author": {"login": "mona"}, "body": "Why?", "url": "u"}]}}]}},
], ids=lambda over: next(iter(over)))
def test_no_repair_goes_alone_where_a_person_may_have_written(factory, over):
    assert factory("repair", REPAIR, **over) == ""


def test_what_is_about_no_pull_request_needs_only_its_repo(factory, world):
    world.settings(user='version = 1\n[[alone]]\ndo = "file"\nrepos = ["octocat/*"]\nsaid = "file what you find"')
    mine = factory.load()
    for repo, said in (("octocat/hello", "file what you find"), ("example/app", "")):
        assert factory.alone.may("file", {"repo": repo}, mine, factory.facts.of(repo, mine)) == said


# ---- mistakes

@pytest.mark.parametrize("mistake, waits", [
    ('[repo."octocat/hello"]\nreview = "huge"', True), ('[repo."example/app"]\nreview = "huge"', False),
    (DOCS.replace("only", "onyl"), True), (DOCS.replace("only", "onyl").replace("octocat", "example"), False),
    ('[on]\nleaev = ["octocat/notes"]', True)])
def test_a_mistake_holds_the_repos_it_is_about_or_all(factory, mistake, waits):
    assert (factory("land", f"{ALL}{mistake}") == "") is waits


def test_a_mistake_about_a_repo_also_holds_what_is_about_no_pull_request(factory, world):
    world.settings(user="""version = 1
[[alone]]
do = "file"
repos = ["octocat/*"]
said = "file what you find"
[repo."octocat/hello"]
review = "huge"
""")
    mine = factory.load()
    assert [bool(factory.alone.may("file", {"repo": repo}, mine, factory.facts.of(repo, mine)))
            for repo in ("octocat/hello", "octocat/notes")] == [False, True]


def test_a_part_that_is_missing_holds_everything(factory):
    assert factory("land", ALL)
    factory.missing.append("the part day-job is not there")
    assert factory("land", ALL) == ""


def test_a_rule_for_repair_covers_a_draft_and_one_that_deploys_as_the_print_says(factory, load):
    broken = {"mergeable": "CONFLICTING", "mergeStateStatus": "DIRTY"}
    for over in ({"isDraft": True}, {"marker": "the public blog\n"}):
        assert factory("repair", REPAIR, **broken, **over)
    about = next(setting.about for setting in load("table").SETTINGS if setting.name == "[[alone]] do")
    assert 'A rule for "repair" also covers a draft, and one that deploys.' in about
