"""scripts/names.py: how items and pull requests are written, found in text, and tied to each other."""
import pytest

KEYS = [r"[A-Z][A-Z0-9]*-\d+"]
HELLO, NOTES = "https://github.com/octocat/hello/pull/7", "https://github.com/octocat/notes/pull/7"


@pytest.fixture
def names(load):
    return load("names")


def tickets(*keys, **over):
    return {key: {"prs": [], "repo": None, "repo_path": None, "closes": None, **over} for key in keys}


# --- the name of a pull request

def test_a_pull_request_is_called_by_its_repo_and_number(names):
    assert names.ref(HELLO) == "hello#7"
    assert names.ref(f"{HELLO}/files#r12") == "hello#7"
    assert names.ref("https://github.com/octocat/.my-dotfiles/pull/819") == ".my-dotfiles#819"


@pytest.mark.parametrize("among, name", [
    (["octocat/hello", "octocat/notes"], "hello#7"),
    (["octocat/hello", "example/hello"], "octocat/hello#7"),
    (["example/Hello"], "octocat/hello#7"),            # GitHub ignores capitals
    (["Octocat/Hello"], "hello#7"),                    # the same repo
    (["example/say-hello", "hello/example"], "hello#7"),
])
def test_the_owner_is_named_where_two_repos_share_a_name(names, among, name):
    assert names.ref(HELLO, among) == name


# --- found in text

def test_items_and_pull_requests_in_their_order_each_once(names):
    text = f"EX-12 waits for hello#7 and EX-9, see [hello#7]({HELLO}), then notes#3 (EX-12)"
    assert names.find(text, tickets("EX-9", "EX-12")) == ["EX-12", "hello#7", "EX-9", "notes#3"]


@pytest.mark.parametrize("text", [
    "read UTF-8 files", "phase-2 of it", "EX-99 is no item here", "EX-123", "NEX-12", "EX-12a", "ex-12",
    "#7", "PR #7 and #12", "look at (#7)", "hello#seven", "hello#7th", "hello #7",
])
def test_what_only_looks_like_a_name_is_nothing(names, text):
    assert names.find(text, tickets("EX-12")) == []


@pytest.mark.parametrize("text", [
    "EX-12", "EX-12.", "(EX-12)", "**EX-12**: go", "feat/EX-12-legacy", "EX-12/EX-12", "«EX-12»"])
def test_a_key_is_found_between_any_signs(names, text):
    assert names.find(text, tickets("EX-1", "EX-12")) == ["EX-12"]


def test_keys_of_any_form_are_found_once_a_part_lists_them(names):
    known = tickets("DOC-018", "fix-dns", "fix-dns-again", "AB2-7", "v1.2")
    text = "DOC-018, then fix-dns-again and AB2-7, not v1x2"
    assert names.find(text, known) == ["DOC-018", "fix-dns-again", "AB2-7"]


def test_without_any_item_only_pull_requests_are_found(names):
    assert names.find("EX-12 and hello#7", {}) == ["hello#7"]


@pytest.mark.parametrize("text", ["hello#12", "octocat/hello#12", "https://github.com/octocat/hello/pull/12"])
def test_an_item_with_a_number_goes_before_a_pull_request(names, text):
    """GitHub numbers issues and pull requests of a repo together, so one number is never both."""
    assert names.find(text, tickets("octocat/hello#12")) == ["octocat/hello#12"]
    assert names.find(text, tickets("octocat/hello#1", "octocat/hello#123", "octocat/say-hello#12")) == ["hello#12"]


def test_a_short_name_that_fits_two_items_is_neither(names):
    known = tickets("octocat/hello#12", "example/hello#12")
    assert names.find("hello#12", known) == ["hello#12"]
    assert names.find("example/hello#12", known) == ["example/hello#12"]


def test_an_item_of_a_file_has_the_short_name_that_its_file_writes(names):
    known = tickets("hello#EX-12", "notes#EX-12", "hello#EX-41b", "hello#dark-mode", "octocat/hello#7", "EX-9")
    assert names.short(known) == {"EX-41b": "hello#EX-41b", "dark-mode": "hello#dark-mode"}


def test_a_name_that_is_a_whole_key_means_that_item_and_not_one_of_a_file(names):
    assert names.meant("EX-12", tickets("EX-12", "hello#EX-12")) == ["EX-12"]


def test_a_pull_request_in_text_gets_the_name_it_has_on_the_list(names):
    text = "octocat/hello#7 https://github.com/octocat/hello/pull/7"
    assert names.find(text, {}) == ["hello#7"]
    assert names.find(text, {}, ["octocat/hello", "example/hello"]) == ["octocat/hello#7"]


def test_a_link_counts_as_what_it_leads_to(names):
    known = tickets("EX-12")
    assert names.find("reviewing https://github.com/octocat/hello/pull/7/files#r12.", known) == ["hello#7"]
    assert names.find("on https://tracker.example/team/issue/EX-12/say-hello", known) == ["EX-12"]
    assert names.find("https://docs.example/guide#12 or https://github.com/octocat/hello/issues/12#n-5", known) == []


def test_links_without_a_space_between_them_are_two(names):
    assert names.find(f"|[one]({HELLO})|[two]({NOTES})|", {}) == ["hello#7", "notes#7"]
    assert names.find(f"{HELLO},{NOTES}", {}) == ["hello#7", "notes#7"]


def test_where_a_name_stands(names):
    text = f"EX-12 + hello#7: look at {NOTES}."
    found = [(text[start:end], name) for start, end, name in names.mentions(text, tickets("EX-12"))]
    assert found == [("EX-12", "EX-12"), ("hello#7", "hello#7"), (NOTES, "notes#7")]


# --- words to ask a reader about

def test_candidates_are_the_words_that_fit_a_pattern(names):
    text = "EX-12, UTF-8, EX-12 again, AEX-9x, doc/fix-dns"
    assert names.candidates(text, KEYS) == ["EX-12", "UTF-8"]
    assert names.candidates(text, [*KEYS, "fix-[a-z]+"]) == ["EX-12", "UTF-8", "fix-dns"]
    assert names.candidates("EX-12 and UTF-8, not NUTF-8", ["EX-(1|12)|UTF-8"]) == ["EX-12", "UTF-8"]
    assert names.candidates(text, []) == []


def test_a_pull_request_is_only_asked_about_where_a_key_would_tie_it(names, pr):
    one = pr(body="Like EX-1 did.\r\n\r\nFixes EX-2\r\n- Part of EX-3\r\nImplements EX-4\r\nSee EX-5 and EX-6 for more",
             title="Say hello (EX-7), not EX-8", headRefName="feat/ex-9-hello")
    assert names.could_tie(one, KEYS) == ["EX-2", "EX-3", "EX-4", "EX-7", "EX-9"]
    known = tickets(*(f"EX-{n}" for n in range(1, 10)))
    assert set(names.tied(one, known)) <= set(names.could_tie(one, KEYS))


# --- ties

@pytest.mark.parametrize("body, title, branch, keys", [
    ("Part of EX-1", "infra: delete the key (EX-98)", "feat/x", ["EX-1", "EX-98"]),
    ("", "infra: delete the old key (EX-98)", "feat/x", ["EX-98"]),
    ("", "lint: read UTF-8 files", "feat/x", []),
    ("", "t", "feat/ex-12-legacy-hello-404-test", ["EX-12"]),
    ("", "t", "fix/legacy-hello-404-test", []),
    ("", "t", "dev/notes-36-x", ["NOTES-36"]),
    ("", "t", "doc-12", ["DOC-12"]),
    ("", "t", "EX-1234/part-two", ["EX-1234"]),
    ("## Why\r\n\r\nFixes EX-7\r\n", "t", "x", ["EX-7"]),
    ("- Fixes EX-7", "t", "x", ["EX-7"]),
    ("* Part of EX-7", "t", "x", ["EX-7"]),
    ("Refs EX-7", "t", "x", ["EX-7"]),
    ("Closes EX-7\nResolves EX-1", "t", "x", ["EX-7", "EX-1"]),
    ("fixes ex-7", "t", "x", ["EX-7"]),
    ('Use "Fixes EX-1234" to auto-close', "t", "x", []),
    ("See EX-7\nFixes EX-7 and more\nFixes: later", "EX-7 again", "x", []),
    ("", "t", "feat/ex-1-ex-7", ["EX-1", "EX-7"]),
    ("", "t", "feat/ex-1.2-hello", ["EX-1"]),
    ("", "t", "feat/flex-7", []),
    ("", "t", "feat/phase-2-dns", []),
    ("Fixes EX-7", "t (EX-7)", "feat/ex-7", ["EX-7"]),
])
def test_what_ties_a_pull_request_to_an_item(names, pr, body, title, branch, keys):
    known = tickets("EX-1", "EX-7", "EX-12", "EX-98", "EX-1234", "NOTES-36", "DOC-12")
    assert names.tied(pr(body=body, title=title, headRefName=branch), known) == keys


def test_the_tracker_can_tie_a_pull_request_itself(names, pr):
    known = {**tickets("EX-1"), **tickets("EX-2", prs=[HELLO])}
    assert names.tied(pr(7, body="Part of EX-1"), known) == ["EX-2", "EX-1"]
    assert names.tied(pr(8), known) == []
    assert names.finishes(pr(7), known) == []


@pytest.mark.parametrize("line", ["Closes #12", "- refs #12", "Part of #12\r"])
def test_a_number_alone_is_an_issue_of_the_same_repo(names, pr, line):
    """As GitHub reads it. `octocat/hello#12` is the issue, whose tracker does not list a pull request that says Refs."""
    one, known = pr(7, body=f"Why.\n\n{line}\n"), tickets("octocat/hello#12", "example/hello#12", "EX-1")
    assert names.tied(one, known) == ["octocat/hello#12"]
    assert names.could_tie(one, [r"[\w.-]+/[\w.-]+#\d+"]) == ["octocat/hello#12"]
    assert names.finishes(one, known) == (["octocat/hello#12"] if "Closes" in line else [])


def test_a_key_that_no_part_listed_ties_nothing(names, pr):
    """One such key once kept the whole board from being drawn."""
    one = pr(body="Fixes EX-404", title="hello (EX-404) (again)", headRefName="feat/phase-2-dns")
    assert names.tied(one, tickets("EX-1")) == []
    assert names.tied(pr(body="Fixes EX-404"), {}) == []


def test_an_item_that_is_over_still_has_its_name(names, pr):
    assert names.tied(pr(body="Fixes EX-1"), {"EX-1": {}}) == ["EX-1"]


def test_only_a_closing_line_finishes_an_item(names, pr):
    one = pr(body="Fixes EX-1\nPart of EX-2\nRefs EX-3\n- resolves EX-4", title="t (EX-5)", headRefName="feat/ex-6")
    known = tickets(*(f"EX-{n}" for n in range(1, 7)))
    assert names.finishes(one, known) == ["EX-1", "EX-4"]
    assert names.tied(one, known) == ["EX-1", "EX-4", "EX-2", "EX-5", "EX-6"]


def test_the_item_that_a_pull_request_finishes_is_its_first(names, pr):
    one = pr(body="Part of EX-9\nFixes EX-12")
    assert names.tied(one, tickets("EX-9", "EX-12")) == ["EX-12", "EX-9"]


def test_a_related_item_ties_only_a_pull_request_that_has_no_other(names, pr):
    """Also when its tracker lists the pull request because of that line."""
    known = {**tickets("EX-12"), **tickets("EX-13", prs=[pr()["url"]])}
    assert names.tied(pr(body="Fixes EX-12\nRefs EX-13"), known) == ["EX-12"]
    assert names.tied(pr(body="Refs EX-13"), known) == ["EX-13"]


def test_a_part_can_have_a_closing_line_of_its_own(names, pr):
    one = pr(body="Implements DOC-018\nImplements EX-1")
    known = {**tickets("EX-1"), **tickets("DOC-018", closes="Implements {key}")}
    assert names.finishes(one, known) == names.tied(one, known) == ["DOC-018"]


def test_a_ticket_that_is_a_file_ties_only_in_its_own_repo(names, pr):
    known = tickets("DOC-018", repo="octocat/Notes", repo_path="docs/tickets/DOC-018.md")
    here, there = (pr(repo=repo, body="Fixes DOC-018") for repo in ("Octocat/notes", "octocat/hello"))
    assert (names.tied(here, known), names.finishes(here, known)) == (["DOC-018"], ["DOC-018"])
    assert (names.tied(there, known), names.finishes(there, known)) == ([], [])
