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
    """may(rules, paths=[…], **what else is so about the PR): the sentence that lets it land, or ""."""
    missing, names = [], ("alone", "facts", "rows", "settings", "store", "parts")
    alone, facts, rows, settings, store, parts = map(load, names)
    monkeypatch.setattr(parts, "wrong", lambda settings: missing)

    def may(rules, *others, sessions={}, number=7, **over):
        world.settings(user=f"version = 1\n{rules}")
        mine = settings.load()
        one = pr(number, **over)
        found = [each for row in rows.build([one, *others], mine, sessions, world.now) for each in row.prs
                 if each["url"] == one["url"]]
        assert found, "the list doesn't show it"
        its = facts.of(one["repo"], mine, one["marker"])
        return "" if alone.against(found[0], mine, its) else alone.rule_for(found[0], mine)

    may.missing, may.store = missing, store
    return may


def test_nothing_happens_without_a_rule_for_it(factory):
    assert factory("") == ""
    assert factory(REPAIR) == ""
    assert factory(ALL, repo="example/app") == ""


def test_the_users_own_sentence_is_the_answer(factory):
    assert factory(ALL) == "green ones of mine may merge"
    assert factory(DOCS + ALL, paths=["docs/a.md"]) == "changes to the docs merge once they are green"
    assert factory(DOCS + ALL, paths=["docs/a.md", "hello.py"]) == "green ones of mine may merge"


def test_a_repo_without_any_checks_is_no_reason_to_wait(factory):
    assert factory(ALL, commits={"nodes": [{"commit": {"statusCheckRollup": None}}]})


# ---- which pull requests wait for a yes whatever a rule says

def test_one_that_the_user_put_aside_waits(factory, world):
    factory.store.save(factory.store.PAUSES(), {"octocat/hello#7": {"until": world.now + 60, "note": "", "set": 1}})
    factory.store.USER().write_text("## Focus order\n\n- hello#8 [hold]\n")
    assert [factory(ALL, number=n) for n in (7, 8)] == ["", ""]
    assert factory(ALL, number=9)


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
    assert factory(ALL)
    assert factory(ALL, **over) == ""


def test_one_whose_session_is_at_work_waits(factory):
    link = "session_01Example"
    assert factory(ALL, session=link)
    assert factory(ALL, session=link, sessions={link: {"name": "hello", "busy": True, "here": False}}) == ""


def test_one_that_brings_another_waits(factory, pr):
    below = pr(8, shas=["b8" * 20])
    assert factory(ALL, below)
    assert factory(ALL, below, shas=["b8" * 20, "a7" * 20]) == ""


def test_one_that_lacks_your_own_review_waits(factory):
    assert factory(f'{ALL}[repo."octocat/*"]\nreview = "each"') == ""


def test_what_you_leave_alone_waits(factory):
    assert factory(f'[on]\nleave = ["Octo Cat"]\n{ALL}') == ""


def test_an_approval_that_says_more_than_yes_waits_for_you_to_read_it(factory):
    assert factory(ALL, reviewDecision="APPROVED")
    assert factory(ALL, reviewDecision="APPROVED", approval=['@mona: "Fine, but rename it first"']) == ""


@pytest.mark.parametrize("path", [
    "software-factory/user.toml", "account.toml", "x/repos.toml", "x/part.toml", ".agents/deploys-on-merge",
    "home/.config/software-factory/words/all/check.md", "modules/software-factory/parts/linear/read.py"])
def test_a_change_to_what_the_factory_itself_goes_by_waits(factory, path):
    assert factory(ALL, paths=["hello.py", path]) == ""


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
    assert factory(ALL, paths=["mine.md"])
    assert factory(ALL, paths=[path]) == ""


# ---- a rule that is kept to some files

@pytest.mark.parametrize("paths, covered", [
    (["docs/a.md", "docs/x/b.md", "README.md"], True),
    (["docs/a.md", "hello.py"], False),
    (["docs2/a.md"], False),
    (["x/docs/a.md"], False),
    (["README.md.py"], False)])
def test_only_means_every_changed_file(factory, paths, covered):
    assert bool(factory(DOCS, paths=paths)) is covered


@pytest.mark.parametrize("path", [
    "docs/hooks/say.py", "docs/.githooks/pre-push", "docs/.husky/pre-commit", "docs/hooks.json",
    "docs/.pre-commit-config.yaml", "docs/lefthook.yml", "docs/CODEOWNERS", "docs/.mcp.json", "docs/.codex/config.toml",
    "docs/.claude/settings.json", "docs/.claude/settings.local.json", "docs/claude-settings.yaml",
    ".github/workflows/test.yml", ".circleci/config.yml", ".claude/approvals.yml", ".claude/agents/reviewer.md"])
def test_what_runs_or_permits_goes_only_with_a_rule_for_the_whole_repo(factory, path):
    rule = DOCS.replace('"README.md"', '".github/", ".circleci/", ".claude/"')
    assert factory(rule, paths=["docs/a.md"]) and factory(ALL, paths=[path])
    assert factory(rule, paths=[path]) == ""


def hook(world, name):
    """What GitHub answers when it is asked whether an agent's plugin lies beside a folder `hooks/`."""
    world.answers({"data": {"p0": {"baseRepository": {"f0": name and {"oid": "1"}, "f1": None}}}}, "hooks.json")


@pytest.mark.parametrize("path", ["docs/hooks/useThing.ts", "docs/hooks/form/useForm.jsx", "docs/hooks/Name.vue"])
def test_product_code_in_a_folder_called_hooks_is_no_hook(factory, world, path):
    hook(world, None)
    assert factory(DOCS, paths=[path])


@pytest.mark.parametrize("path, name", [
    ("docs/hooks/pane.tsx", "docs/hooks/hooks.json"), ("docs/.claude/hooks/stop.ts", None),
    ("docs/.codex/hooks/stop.js", None), ("docs/hooks/useThing.ts", False)],
    ids=["in a plugin", "of Claude Code", "of Codex", "GitHub does not answer"])
def test_but_that_of_an_agent_is_one(factory, world, path, name):
    if name is not False:
        hook(world, name)
    assert factory(ALL, paths=[path])
    assert factory(DOCS, paths=[path]) == ""


# ---- mistakes

@pytest.mark.parametrize("mistake, waits", [
    ('[repo."octocat/hello"]\nreview = "huge"', True), ('[repo."example/app"]\nreview = "huge"', False),
    (DOCS.replace("only", "onyl"), True), (DOCS.replace("only", "onyl").replace("octocat", "example"), False),
    ('[on]\nleaev = ["octocat/notes"]', True)])
def test_a_mistake_holds_the_repos_it_is_about_or_all(factory, mistake, waits):
    assert (factory(f"{ALL}{mistake}") == "") is waits


def test_a_part_that_is_missing_holds_everything(factory):
    assert factory(ALL)
    factory.missing.append("the part day-job is not there")
    assert factory(ALL) == ""
