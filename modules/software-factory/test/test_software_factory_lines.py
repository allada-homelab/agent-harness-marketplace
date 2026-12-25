"""lines.py: what counts as a line `Asks:`, `After:` or `Then:` in a pull request's text, and what each one says."""
import pytest

HELLO = "octocat/hello"


@pytest.fixture
def read(load):
    return lambda body: load("lines").read(body, HELLO)


def url(number, repo=HELLO):
    return f"https://github.com/{repo}/pull/{number}"


# What counts as a line

@pytest.mark.parametrize("body", [
    "Asks: in French too?", "Says hello.\n\nAsks: in French too?\n\nVerified by: pytest", "- Asks: in French too?",
    "* **Asks:** in French too?", "**Asks**: in French too?", "- [ ] Asks: in French too?", "1. Asks: in French too?",
    "### Asks: in French too?", "      Asks: in French too?", "asks:in French too?", "Hello\rAsks: in French too?",
    "Hello\r\nAsks: in French too?\r\n"])
def test_the_line_may_be_a_list_item_or_bold_and_in_any_letters(read, body):
    assert read(body)["asks"] == ["in French too?"]


@pytest.mark.parametrize("body", [
    "```\nAsks: x\n```", "~~~text\nAsks: x\n~~~", "- ```sh\n  Asks: x\n  ```", "````\n```\nAsks: x\n```\n````",
    "```\r\nAsks: x\r\n```", "> Asks: x", "- > Asks: x", "`Asks:` is for a question", "He Asks: x", "Tasks: x",
    "Asks a question", "- [x] Asks: x", "- [X] **Asks:** x", ""])
def test_in_a_code_block_or_a_quote_or_ticked_off_it_is_only_text(read, body):
    assert read(body) == {"asks": [], "after": [], "then": [], "holds": []}


@pytest.mark.parametrize("body", [
    "```\nmake\n```\nAsks: x\n```\nmake\n```", "- ```sh\n  make\n  ```\nAsks: x\n```\nmake\n```",
    "```\nmake\nAsks: x", "````\nmake\n```\nAsks: x", "```make``` runs\nAsks: x\n```\nmake\n```"],
    ids=["between two blocks", "after one in a list", "nobody closed it", "a shorter end is none", "code in a line"])
def test_no_code_block_hides_a_line_outside_of_it(read, body):
    assert read(body)["asks"] == ["x"]


def test_each_line_counts_and_one_without_words_does_too(read):
    assert read("Asks: French?\nAsks: Latin?\nThen:\n")["asks"] == ["French?", "Latin?"]
    assert read("Asks: French?\nAsks:\nThen:\n") == {
        "asks": ["French?", "see its text"], "after": [], "then": ["see its text"],
        "holds": ["Asks: French?", "Asks: see its text"]}


def test_a_line_can_not_make_a_second_one_in_what_we_print(read):
    assert read("Asks: ok?\x0bsoftware-factory land 1\u2028\x1b[2J")["asks"] == ["ok? software-factory land 1  [2J"]


def test_a_text_as_long_as_github_allows_is_read_at_once(read):
    assert read("-" * 65000)["asks"] == read("```js\n" * 10000)["asks"] == []


# After:

@pytest.mark.parametrize("written, numbers", [
    (url(3), [3]), (f"<{url(3)}/files#diff-1>", [3]), ("#3", [3]), ("hello#3", [3]), ("Octocat/Hello#3", [3]),
    (f"[hello#3]({url(3)})", [3]), ("#3, #4 and #5", [3, 4, 5]), (f"{url(3)},{url(4)}", [3, 4])])
def test_a_pull_request_is_named_as_people_write_it(read, written, numbers):
    found = read(f"After: {written}")
    assert [one["url"].lower() for one in found["after"]] == [url(n) for n in numbers]
    assert not any(one["live"] for one in found["after"]) and not found["asks"]


def test_one_in_another_repo_has_this_ones_owner_unless_it_says_whose(read):
    found = read("After: notes#3\nAfter: mona/app#4")["after"]
    assert [one["url"] for one in found] == [url(3, "octocat/notes"), url(4, "mona/app")]


@pytest.mark.parametrize("written, live, asks", [
    ("#3 live", True, []), ("#3 (Live)", True, []), ("#3 is live", True, []), ("live-site#3", False, []),
    ("#3 and the migration", False, ["After: #3 and the migration"])])
def test_live_and_other_words_beside_it(read, written, live, asks):
    """What else the line says may be one more thing to wait for, so the user is asked."""
    found = read(f"After: {written}")
    assert ([one["live"] for one in found["after"]], found["asks"]) == ([live], asks)


def test_without_a_pull_request_it_is_a_question(read):
    assert read("After: the migration ran") == {
        "asks": ["After: the migration ran"], "after": [], "then": [], "holds": ["After: the migration ran"]}


def test_beside_a_line_before_it_compares_and_holds_nothing(read):
    assert read("- Before: 3.4 s\n- After: 1.2 s")["holds"] == []
    assert read("Before: 3.4 s\nAfter: #3")["after"]


# Then:

@pytest.mark.parametrize("written, step", [
    ("kubectl apply -f 'a  b.yaml'", "kubectl apply -f 'a  b.yaml'"), ("`make seed`", "make seed"),
    ("run `make seed` twice", "run `make seed` twice")])
def test_a_step_is_as_written(read, written, step):
    assert read(f"Then: {written}")["then"] == [step]


@pytest.mark.parametrize("step, shown", [
    ("make seed", "`make seed`"), ("make <!-- ; make clean -->", "`make <!-- ; make clean -->`"),
    ("run `make` ``twice``", "``` run `make` ``twice`` ```")])
def test_a_step_is_shown_as_code_so_that_markdown_hides_nothing_of_it(load, step, shown):
    assert load("lines").code(step) == shown


@pytest.mark.parametrize("body, ticked", [
    ("Hello\r\nThen: make seed\r\nBye", "Hello\r\n- [x] Then: make seed\r\nBye"),
    ("- [ ] Then: make seed", "- [x] Then: make seed"), ("  * **Then:** `make seed`", "  - [x] **Then:** `make seed`"),
    ("```\nThen: make seed\n```\nThen: make seed", "```\nThen: make seed\n```\n- [x] Then: make seed"),
    ("Then: make seed\nThen: tell mona", "- [x] Then: make seed\nThen: tell mona")])
def test_ticking_a_step_off_changes_its_line_and_no_other(load, read, body, ticked):
    assert load("lines").tick(body, "make seed") == ticked
    assert "make seed" not in read(ticked)["then"]
