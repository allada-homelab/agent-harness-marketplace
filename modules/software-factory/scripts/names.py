"""How items and pull requests (PRs) are written, found in text and tied to each other. Only this file knows it.

A PR is `hello#7`, or `octocat/hello#7` when two repos on the list are both called `hello`. `#7` alone could be in any
repo, so it names nothing. An item is written as its part lists it, such as `EX-12` or `octocat/hello#12`, and a word is
an item only when a part has listed it: `UTF-8` and `phase-2` look like keys and are none.

`tickets` is {key: record} as `items.known()` gives it."""
import re
from collections import Counter

PULL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)")
LINK = r"""https?://[^\s<>()\[\]|,"'`]*[\w/]"""
PULL_NAME = r"(?:[\w.-]+/)?[\w.-]+#\d+(?!\w)"
BRACKETS = re.compile(r"\(([^()]+)\)")
# Alone on a line of a PR's text: the trackers' words for "done once this merges", for a step of an item, and for
# something that is only related.
FINISH = ("Fixes {key}", "Closes {key}", "Resolves {key}")
STEP = ("Part of {key}",)
RELATED = ("Refs {key}",)


def full(url):
    """The name of the PR at `url` with its owner, which stays the same whatever stands beside it."""
    return "#".join(PULL.match(url).groups())


def ref(url, among=()):
    """The name of the PR at `url`. `among`: the repos ("octocat/hello") whose PRs stand beside it."""
    return _name(full(url), (), among)


def _name(written, tickets, among):
    """What `written` is called here: an item's key as it is, `hello#12` as the item octocat/hello#12 when there is one,
    else a PR, with its owner only where `among` has another repo of that name."""
    if written in tickets:
        return written
    whole, _, number = written.partition("#")
    owner, _, name = whole.lower().rpartition("/")
    if not owner:
        items = [key for key in tickets if key.endswith(f"/{written}")]
        return items[0] if len(items) == 1 else written
    if any(other.lower() != whole.lower() and other.lower().endswith(f"/{name}") for other in among):
        return written
    return f"{whole[-len(name):]}#{number}"


def _any_of(tickets):
    """A pattern for each of these keys as a whole word."""
    keys = "|".join(re.escape(key) for key in sorted(tickets, key=len, reverse=True))
    return rf"(?<!\w)(?:{keys or '(?!)'})(?!\w)"


def mentions(text, tickets, among=()):
    """(start, end, name) of each item and PR that the text names, in order. A link counts as what it leads to, a PR or
    an item with its key in the address; any other link names nothing."""
    item = _any_of(tickets)
    for m in re.finditer(rf"({LINK})|{PULL_NAME}|{item}", text):
        written = m[0]
        if m[1]:
            if pull := PULL.match(written):
                written = "#".join(pull.groups())
            elif inside := re.search(item, written):
                written = inside[0]
            else:
                continue
        yield m.start(), m.end(), _name(written, tickets, among)


def find(text, tickets, among=()):
    """The items and PRs that the text names, in order, each once."""
    return list(dict.fromkeys(name for _, _, name in mentions(text, tickets, among)))


def shown(name, tickets, among=()):
    """What an item or PR that is kept under its whole name is called here."""
    return next(iter(find(name, tickets, among)), name)


def short(tickets):
    """{name: key} of the items with their repo in front, such as `hello#EX-12`: the name as its file writes it. Without
    a number alone, which could be in any repo, and without what two keys end in or what is a whole key itself."""
    names = {key: key.partition("#")[2] for key in tickets}
    many = Counter(names.values())
    return {name: key for key, name in names.items() if name and not name.isdigit() and many[name] == 1
            and name not in tickets}


def meant(word, tickets, among=()):
    """`find` for a word that somebody typed: EX-41b is the item hello#EX-41b too (`short`)."""
    its = short(tickets).get(word)
    return [its] if its else find(word, tickets, among)


def candidates(text, patterns):
    """Words that fit a part's `key` pattern. Only its reader knows whether they are items, so they are good for asking
    it (`known`) and for nothing else."""
    return list(dict.fromkeys(m[0] for pattern in patterns
                              for m in re.finditer(rf"(?<!\w)(?:{pattern})(?!\w)", text)))


def could_tie(pr, patterns):
    """The candidates that tie a PR (`tied`) if they are items. Not every one in its text: what a reader is asked about,
    it lists."""
    lines = re.findall(r"^\s*(?:[-*] )?(?:[^\W\d]+ ){1,3}(\S+)\s*$", _body(pr), re.M)
    branch = pr["headRefName"]
    return candidates("\n".join([*lines, *BRACKETS.findall(pr["title"]), branch, branch.upper()]), patterns)


def tied(pr, tickets):
    """The items a PR belongs to: those it finishes, then those that name it themselves (`prs`) or that are named by a
    line of its text, by `(…)` in its title or in its branch. A related one counts only when there is no other. Anywhere
    else a key is only talk."""
    related = _its_own(pr, tickets, _on_a_line(pr, tickets, RELATED))
    by_tracker = [key for key, ticket in tickets.items()
                  if pr["url"] in (ticket.get("prs") or ()) and key not in related]
    by_title = [key for key in BRACKETS.findall(pr["title"]) if key in tickets]
    written = {key.lower(): key for key in tickets}
    by_branch = [written[m.lower()] for m in re.findall(_any_of(tickets), pr["headRefName"], re.I)]
    return _its_own(pr, tickets, [*_on_a_line(pr, tickets), *by_tracker, *_on_a_line(pr, tickets, STEP), *by_title,
                                  *by_branch]) or related


def finishes(pr, tickets):
    """The tied items that are done once this PR has merged."""
    return _its_own(pr, tickets, _on_a_line(pr, tickets))


def asks(branch):
    """The keys of an ask without an item that this branch can be for. `pr-flow start dark-mode` makes the branch
    `feat/dark-mode`, and `fix-login` is `fix/login`. Good for looking up a claim or a worker, and for nothing else."""
    key = branch.replace("/", "-")
    return [key, key.removeprefix("feat-")]


def _body(pr):
    """A PR's text, with each `#12` as GitHub reads it: an issue of the same repo."""
    return re.sub(r"(?<!\S)(?=#\d+(?!\w))", PULL.match(pr["url"])[1], pr["body"])


def _on_a_line(pr, tickets, lines=()):
    """The items with one of these lines in the PR's text, alone or as a list item, in capitals or not. Without `lines`
    those that it finishes: `closes` in a record is the line that its part wants."""
    keys = {line.replace("{key}", key).lower(): key for key, ticket in tickets.items()
            for line in lines or (*FINISH, ticket.get("closes") or FINISH[0])}
    said = (re.sub(r"^[-*] ", "", line.strip()).lower() for line in _body(pr).splitlines())
    return [keys[line] for line in said if line in keys]


def _its_own(pr, tickets, keys):
    """Each key once, without the items that are a file in another repo: there DOC-018 is something else."""
    here = PULL.match(pr["url"])[1].lower()
    return [key for key in dict.fromkeys(keys)
            if not tickets[key].get("repo_path") or (tickets[key].get("repo") or "").lower() == here]
