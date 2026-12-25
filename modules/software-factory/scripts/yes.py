"""The user's yes to a list: which pull requests (PRs) their words name, what changed since they saw them, the command
that lands the rest, and what they have to be asked first.

It lands nothing itself. A yes covers what the list showed and no more: not a deploy, not another PR that comes along,
not a commit that is newer than the list. What it doesn't cover is asked, and whatever needs that PR waits with it."""
import json
import os
import re
from typing import NamedTuple

import facts
import my_prs
import names
import pauses
import rows
import sets
import settings
import ship
import store
from lines import asked, code

NUMBERS = re.compile(r"(\d+)(?:-(\d+))?")
URL = re.compile(rf"{names.PULL.pattern}(?:[/?#].*)?", re.I)
NAME = re.compile(r"((?:[\w.-]+/)?[\w.-]+)#(\d+)")
FORMS = "Name a row (4), rows (1-4), a pull request (hello#7), its URL, or `green`"
ON_A_NEW_LIST = "to land it as it is now, name it on a new list"


class Landing(NamedTuple):
    url: str
    ref: str
    repo: str
    sha: str                 # the commit the list showed: pr-flow lands no other
    after: tuple[str, ...]   # URLs of those that must have landed before this one is tried
    at_work: str             # why somebody still seems to be at work on it, or ""
    then: dict[str, bool]    # {what is to do after its merge: whether they agreed to that}
    aside: str               # what this yes does about a pause or hold that is on it, or ""


class Answer(NamedTuple):
    said: str
    yes: list[str]                 # refs, as the next three
    deploy: list[str]
    answered: list[str]
    then: list[str]
    lands: list[Landing]
    joined: list[str]              # URLs of those that `joined` puts together
    asks: list[tuple[str, str]]    # (ref, what is asked)
    cannot: list[tuple[str, str]]  # (ref, why not)
    left: list[tuple[str, str]]    # (ref, why "the green ones" does not cover it)
    number: int                    # of its note, for `software-factory land`


def chosen(words, listed):
    """The URLs that these words name. A word that names nothing on the list raises ship.Fail: a yes that is understood
    in part is misunderstood."""
    found = set()
    for word in words:
        if word == "green":
            found |= {url for url, pr in listed.items() if pr["ok"]}
        elif m := NUMBERS.fullmatch(word):
            first, last = int(m[1]), int(m[2] or m[1])
            numbers = {pr["row"] for pr in listed.values()}
            if first > last or not {first, last} <= numbers:
                raise ship.Fail(f"{word} is not on the list, whose last open one is row {max(numbers, default=0)}")
            found |= {url for url, pr in listed.items() if first <= pr["row"] <= last}
        elif m := URL.fullmatch(word) or NAME.fullmatch(word):
            found.add(named(word, m[1].lower(), m[2], listed))
        elif word.startswith("#"):
            raise ship.Fail(f"{word} alone could be in any repo. {FORMS}")
        else:
            raise ship.Fail(f"can't read {word!r}. {FORMS}")
    return found


def only_merges(words, shown):
    """Raises ship.Fail for a number whose row asks for something else (`rows.save`)."""
    for m in filter(None, map(NUMBERS.fullmatch, words)):
        for row in shown:
            if not row["prs"] and int(m[1]) <= row["n"] <= int(m[2] or m[1]):
                raise ship.Fail(f'row {row["n"]} asks for no merge but says "{row["section"]}": a yes to it lands '
                                "nothing")


def swept(words, listed):
    """{url: what is asked} of what only a range names, and the user may not have noticed in it: a draft, or one that
    their settings leave alone. Finished drafts are meant when the range begins or ends among them. What is left alone
    comes last on the list, so there the whole range has to stand."""
    section = {pr["row"]: pr["section"] for pr in listed.values()}
    found, meant = {}, set()
    for word in words:
        m = re.fullmatch(r"(\d+)-(\d+)", word)
        ends = {section[int(m[1])], section[int(m[2])]} if m else set()
        for url in chosen([word], listed):
            pr = listed[url]
            if m and pr["draft"] and not (pr["section"] == "drafts" and "drafts" in ends):
                found[url] = "a draft, which your range took along: if you have read it, name it by itself"
            elif m and pr["section"] == "left" and ends != {"left"}:
                found[url] = "one that your settings leave alone, which your range took along: name it by itself"
            else:
                meant.add(url)
    return {url: ask for url, ask in found.items() if url not in meant}


def mistake(repo, its, mine):
    """What is wrong in the settings about this repo, or "": nobody knows what such a line should have said."""
    wrong = [m.text for m in settings.about(repo, mine.mistakes) if not m.lands] + its["wrong"]
    return f"your settings have a mistake about its repo, mend it first: {wrong[0]}" if wrong else ""


def named(word, repo, number, listed):
    """The URL of the one listed PR with this number in this repo, whose owner may be left out."""
    fit = [url for url in listed if f"/{url.lower()}".endswith(f"/{repo}/pull/{number}")]
    if not fit:
        raise ship.Fail(f"{word} is not on the list shown last, or its row there asks for no merge. `software-factory "
                        f"list` shows every open pull request. {FORMS}")
    if len(fit) > 1:
        raise ship.Fail(f"{word} could be {' or '.join(listed[url]['ref'] for url in fit)}")
    return fit[0]


def sister(url, ref):
    """The URL of the PR `ref` in the same repo as `url`."""
    return f"{url.rpartition('/')[0]}/{ref.rpartition('#')[2]}"


def words_for(refs):
    """hello#7, hello#8 and hello#9"""
    return " and ".join(filter(None, (", ".join(refs[:-1]), refs[-1])))


def missing(pr, its):
    """What stands between a PR and its merge, whatever the user says, or "". So not a question of its text."""
    pr = {**pr, "asks": []}
    if pr["state"] != "OPEN":
        return f"it was {pr['state'].lower()} meanwhile"
    action = my_prs.next_action(pr, its)
    if pr["isDraft"] and action.who == "you":
        # Naming a draft takes it out of draft, so what counts is what it lacks after that.
        action = my_prs.next_action({**pr, "isDraft": False}, its)
    return "" if action.step == "merge" else action.action


def against(pr, its):
    """What is against a PR but for its own checks and conflicts, or "". It lands joined with others, which are checked
    together: what somebody wrote on it, or did with it, still holds."""
    return missing({**pr, "mergeable": "MERGEABLE", "mergeStateStatus": "CLEAN", "pushed": "2000-01-01T00:00:00+00:00",
                    "commits": {"nodes": []}}, {**its, "must_run": []})


def written(pr, seen):
    """What holds the PR back by its own text and `seen`, its row on the list or its entry in a note, did not have, or
    "". Whoever can write that text can do so at any time."""
    new = [f'"{line}"' for line in pr["holds"] if line not in seen.get("holds", ())]   # version 0.2.0 noted none
    return f"its text says since you saw it: {' and '.join(new)}" if new else ""


def from_the_default_branch(title, pr):
    """Is this the title git or GitHub gives a merge of the repo's default branch?"""
    main, repo = re.escape(pr["default"]), re.escape(pr["repo"])
    merged = rf"remote-tracking branch '(origin|upstream)/{main}'|branch '{main}'( of \S+[:/]{repo})?"
    return re.fullmatch(rf"Merge ({merged})( into \S+)?", title)


def changed(seen, pr):
    """What was pushed since the list, in words, or "" when that is at most the default branch. This trusts the titles
    of the commits. pr-flow doesn't: it gets the commit the list showed, and lands nothing when the files disagree."""
    if pr["headRefOid"] == seen["sha"]:
        return ""
    commits = [node["commit"] for node in pr["history"]["nodes"]]
    place = next((i for i, c in enumerate(commits) if c["oid"] == seen["sha"]), len(commits))
    later = commits[place + 1:]
    own = [c for c in later if not from_the_default_branch(c["messageHeadline"], pr)]
    if later and not own:
        return ""
    what = f"its commits were replaced, the last one is by {pr['last_author']}"
    if own:
        authors = dict.fromkeys((c["author"] or {}).get("name") or "somebody" for c in own)
        what = f"{len(own)} commit{'s' if len(own) > 1 else ''} by {' and '.join(authors)}"
    compare = f"https://github.com/{pr['repo']}/compare/{seen['sha']}...{pr['headRefOid']}"
    return f"changed since you saw it: {what}. See {compare} ({ON_A_NEW_LIST})"


def in_order(urls, needs):
    """Those that others need come first. Of two that need each other, the first on the list does."""
    left, done = list(urls), []
    while left:
        ready = [url for url in left if not set(needs[url]) & set(left)] or left
        done.append(ready[0])
        left.remove(ready[0])
    return done


class Check:
    """The PRs of one yes against GitHub now. Each ends in one of `lands` (in their order), `asks` ({url: what is
    asked}) or `cannot` ({url: why not}). `needs`: which others of this yes land before one, `first`: those of them that
    must not land after it. Two that hold the same commits need each other, and either may go first."""

    def __init__(self, wanted, agreed, unsaid, listed, known, mine, answered=()):
        self.wanted, self.agreed, self.unsaid, self.answered = wanted, agreed, unsaid, answered
        self.listed, self.known, self.mine = listed, known, mine
        self.open = still_open(known)
        self.names = {url: pr["ref"] for prs in (known, listed) for url, pr in prs.items()}
        self.lands, self.asks, self.cannot, self.needs, self.first = [], {}, {}, {}, {}
        for url in wanted:
            self.judge(url)
        self.hold_back()
        self.lands = in_order(self.lands, self.needs)
        for place, url in enumerate(self.lands):
            if late := [other for other in self.first[url] if other not in self.lands[:place]]:
                self.asks[url] = [f"it can land only after {self.refs(late)}, which waits for it in turn: mend one of "
                                  "the texts"]
        self.lands = [url for url in self.lands if url not in self.asks]
        self.hold_back()

    def judge(self, url):
        pr = self.known.get(url)
        if not pr:
            self.cannot[url] = "GitHub no longer shows it"
            return
        its = facts.of(pr["repo"], self.mine, pr["marker"])
        if lacks := missing(pr, its):
            self.cannot[url] = lacks
            return
        along, below = self.along(url), self.below(pr)
        self.first[url] = [other for other in (below, *(one["url"] for one in pr["after"])) if other in self.wanted]
        self.needs[url] = [*(other for other in along if other in self.wanted), *self.first[url]]
        if asks := [*self.about_itself(url, its), *self.about_others(pr, along, below)]:
            self.asks[url] = asks
        else:
            self.lands.append(url)

    def along(self, url):
        """The PRs whose commits this one lands too: those the list named, because its commits are still those even when
        the other PR was rewritten, and those that come along only now. Not what has merged meanwhile."""
        urls = {pr["ref"]: other for other, pr in self.open.items()}
        now = [urls[ref] for ref in sets.brings(self.known[url], list(self.open.values()))]
        found = dict.fromkeys([*(sister(url, ref) for ref in self.listed[url]["brings"]), *now])
        return [other for other in found if self.known[other]["state"] != "MERGED"]

    def below(self, pr):
        """The URL of the open PR whose branch this one aims at, or None."""
        if pr["baseRefName"] == pr["default"]:
            return None
        return next((url for url, other in self.open.items() if other["ref"] == pr["onto"]), None)

    def about_itself(self, url, its):
        """What the list did not show about this PR, and what a yes to it has to name."""
        pr, seen = self.known[url], self.listed[url]
        if url in self.unsaid:
            yield self.unsaid[url]
        if change := changed(seen, pr):
            yield change
        if new := written(pr, seen):
            yield f"{new} ({ON_A_NEW_LIST})"
        elif late := [question for question in pr["asks"] if question not in seen["asks"]]:
            yield f"{asked(late)} ({ON_A_NEW_LIST})"
        elif pr["asks"] and url not in self.answered:
            yield asked(pr["asks"])
        if pr["isDraft"] and not seen["draft"]:
            yield f"it was made a draft again after you saw it ({ON_A_NEW_LIST})"
        if new := [note for note in pr["approval"] if note not in seen["approval"]]:
            yield f"first read {'; '.join(new)}, which the list did not show ({ON_A_NEW_LIST})"
        merged = {other["headRefName"] for other in self.known.values() if other["state"] == "MERGED"}
        if pr["baseRefName"] == pr["default"] and seen["base"] not in {pr["default"], *merged}:
            yield (f'it aimed at branch "{seen["base"]}" when you saw it, and at {pr["default"]} now, so it lands what that '
                   f"branch holds too ({ON_A_NEW_LIST})")
        if wrong := mistake(pr["repo"], its, self.mine):
            yield wrong
        deploys = rows.deploys(pr, its["deploys"])
        if deploys and url not in self.agreed:
            # Not its row: a new list may have been shown before they answer, and there another one has that number.
            yield f'its merge deploys: {words_for(deploys)}. Say "deploy {seen["ref"]}"'

    def about_others(self, pr, along, below):
        """The PRs that would land with this one, and the branch it would land in."""
        closed = [url for url in along if url not in self.open]
        if closed:
            yield f"it holds the commits of {self.refs(closed)}, which was closed without a merge ({ON_A_NEW_LIST})"
        more = [url for url in along if url not in closed and url not in self.wanted]
        if more:
            every = {1: "Both", 2: "All three"}.get(len(more), f"All {len(more) + 1}")
            unseen = [f" ({self.refs([url])} is not on this list, it is old or hidden by your settings: {url})"
                      for url in more if url not in self.listed]
            yield f"It brings {self.refs(more)}. {every}?{''.join(unseen)}"
        if below:
            if below not in self.wanted:
                yield f"it can land only after {self.refs([below])}: name both"
        elif pr["onto"]:
            yield (f"it can land only after {pr['onto']}, which is not on this list, it is old or hidden by your settings: "
                   f"{sister(pr['url'], pr['onto'])}")
        elif pr["baseRefName"] != pr["default"]:
            yield (f'it aims at branch "{pr["baseRefName"]}", not {pr["default"]}: change that on GitHub and name it '
                   "on a new list, or merge it on GitHub yourself")
        for one in pr["after"]:
            if one["url"] not in (*self.wanted, *along, below):
                more = ": name both" if one["url"] in self.listed else f", which is not on this list: {one['url']}"
                yield f"it can land only after {one['ref']}{more}"

    def hold_back(self):
        """Takes out what needs another PR of this yes that doesn't land."""
        while held := next(((url, other) for url in self.lands for other in self.needs[url]
                            if other not in self.lands), None):
            url, other = held
            self.lands.remove(url)
            why = f"it can land only after {self.refs([other])}"
            if other in self.asks:
                self.asks[url] = [f"{why}, which asks you something first"]
            else:
                self.cannot[url] = f"{why}, which can't land now"

    def refs(self, urls):
        return words_for([self.names[url] for url in urls])


def still_open(known):
    return {url: pr for url, pr in known.items() if pr["state"] == "OPEN"}


def takes_merge_commits(repo):
    """Whether the repo allows merge commits and no rule of its default branch forbids them. A rule that GitHub does not
    show stops pr-flow later."""
    branch = repo["defaultBranchRef"]
    rules = (branch["rules"] or {"nodes": []})["nodes"]
    linear = (branch["refUpdateRule"] or {}).get("requiresLinearHistory") or any(
        rule["type"] == "REQUIRED_LINEAR_HISTORY" for rule in rules)
    limits = [some for rule in rules if (some := (rule["parameters"] or {}).get("allowedMergeMethods"))]
    return repo["mergeCommitAllowed"] and not linear and all("MERGE" in some for some in limits)


def joined(prs, now, its):
    """Those of one repo's `prs` that land together: joined in one branch and checked once. `prs` is as a note has
    them, lower ones first, and `now` what GitHub says of each. Not one whose newest commit is another than the agreed
    one, and none where the default branch takes no merge commits or a person clears each PR: nobody has cleared a
    joined one."""
    there, fit = {url for url, pr in now.items() if pr["state"] == "MERGED"}, []
    for one in prs:
        if not there.issuperset(one["after"]):
            continue
        pr = now[one["url"]]
        aims = {pr["baseRepository"]["defaultBranchRef"]["name"], *(now[url]["headRefName"] for url in one["after"])}
        if pr["state"] == "OPEN" and pr["headRefOid"] == one["sha"] and pr["baseRefName"] in aims:
            there.add(one["url"])
            fit.append(one)
    by_a_person = its["approved_by"] != "github" or its["person_checks"] or its["before_merge"]
    those = [now[one["url"]] for one in fit]
    if (len(fit) < 2 or by_a_person or any(pr["reviewDecision"] for pr in those)
            or not takes_merge_commits(those[0]["baseRepository"])):
        return []
    return fit


def left_out(listed, green, busy, aside):
    """{url: why "the green ones" does not cover it}: what the list did not call green, though it needs nothing but the
    user, and what somebody is `busy` on since, or the user has put `aside`."""
    could = {pr["ref"] for pr in listed.values() if pr["section"] == "merge"}
    left = {}
    for url, pr in listed.items():
        if pr["section"] in ("merge", "drafts") and not pr["ok"] or pr["section"] == "you" and pr["asks"]:
            more = [ref for ref in pr["brings"] if ref not in could]
            left[url] = ("a draft" if pr["draft"] else asked(pr["asks"]) if pr["asks"] else pr["at_work"] or pr["aside"]
                         or ("no review" if pr["no_review"] else "") or (f"brings {words_for(more)}" if more else "")
                         or "your settings have a mistake about its repo")
    for url in green:
        if why := busy.get(url) or "; ".join(why for why, _ in aside.get(url, ())):
            left[url] = why
    return left


def read(words, but, deploy, said, now, answered=(), then=()):
    """What lands, what is asked first and what can't land. Raises ship.Fail when the answer or GitHub can't be read."""
    if not said.strip():
        raise ship.Fail("--said takes the user's own words: without them there is no yes")
    shown = rows.shown()
    if shown is None:
        raise ship.Fail("No list was shown in this session. Run: software-factory list")
    no_merge = {str(row["n"]) for row in shown if not row["prs"]}
    but = [word for word in but if word not in no_merge]   # "but not 2", where 2 is a question: it lands nothing anyway
    only_merges([*words, *but, *deploy, *answered, *then], shown)
    listed = {pr["url"]: {**pr, "row": row["n"], "section": row["section"]}
              for row in shown if row["section"] != "owed" for pr in row["prs"]}
    for row, merged in ((row, row["prs"][0]) for row in shown if row["section"] == "owed"):
        if {str(row["n"]), merged["ref"], merged["url"]}.intersection([*words, *but]):
            raise ship.Fail(f"{merged['ref']} is merged already. Once its step is done: "
                            f"software-factory done {row['n']}")
    one_by_one, out = chosen([word for word in words if word != "green"], listed), chosen(but, listed)
    green = chosen(["green"] if "green" in words else [], listed)
    agreed, answered, then = (chosen(those, listed) for those in (deploy, answered, then))
    for those, what in ((agreed, "deploy"), (answered, "question"), (then, "step after the merge")):
        if stray := [pr["ref"] for url, pr in listed.items() if url in those - one_by_one - green]:
            raise ship.Fail(f"{words_for(stray)} is named for its {what}, but not to land")

    # A PR can bring along any other of its repo, also one that the list only named.
    repos = {url.rpartition("/")[0] for url in (one_by_one | green) - out}
    near = [url for url in listed if url.rpartition("/")[0] in repos]
    mine = settings.load()
    brought = [sister(url, ref) for url in near for ref in listed[url]["brings"]]
    known = my_prs.reread(list(dict.fromkeys(near + brought))) if near else {}
    now_open = [*still_open(known).values()]
    busy, aside = sets.busy(now_open, sets.sessions(), now), pauses.set_aside(now_open, now)
    left = left_out(listed, green, busy, aside) if "green" in words else {}
    wanted = [url for url in listed if url not in out and (url in one_by_one or url in green and url not in left)]

    unsaid = swept([word for word in words if word != "green"], listed)
    check = Check(wanted, agreed, unsaid, listed, known, mine, answered)
    name = {url: pr["ref"] for url, pr in listed.items()}
    lands = [Landing(url, name[url], known[url]["repo"], listed[url]["sha"],
                     tuple(other for other in check.lands[:place] if other in check.needs[url]),
                     busy[url], {step: url in then and step in listed[url]["then"] for step in known[url]["then"]},
                     "; ".join(done for _, done in aside.get(url, ())))
             for place, url in enumerate(check.lands)]
    noted = [{"url": landing.url, "sha": landing.sha, "after": landing.after, "holds": known[landing.url]["holds"],
              "then": [step for step, yes in landing.then.items() if yes]} for landing in lands]
    together = []
    for repo in dict.fromkeys(landing.repo for landing in lands):
        its = [one for one, landing in zip(noted, lands) if landing.repo == repo]
        together += [one["url"] for one in joined(its, known, facts.of(repo, mine))]
    number = note({"at": now, "session": os.environ.get("CLAUDE_CODE_SESSION_ID", ""), "said": said, "lands": noted,
                   "deploys": [url for url in check.lands if url in agreed],
                   "asked": [url for url in wanted if url in check.asks]})
    pauses.end(check.lands)
    named_for = ([name[url] for url in wanted if url in those] for those in (wanted, agreed, answered, then))
    return Answer(said, *named_for, lands, together,
                  [(name[url], ask) for url in wanted for ask in check.asks.get(url, ())],
                  [(name[url], check.cannot[url]) for url in wanted if url in check.cannot],
                  [(name[url], left[url]) for url in listed if url in left.keys() - out - one_by_one], number)


def notes():
    return settings.state() / "yes.jsonl"


def last_named(url):
    """When the user last named this PR in a yes, whether it could land then or not; 0 when they never did."""
    return max((yes["at"] for yes in map(json.loads, store.lines(notes())) if not yes.get("alone")
                and url in (*(one["url"] for one in yes["lands"]), *yes["asked"])), default=0)


def numbered(number):
    """The note with this number, or {}."""
    lines = store.lines(notes())
    return json.loads(lines[number - 1]) if 0 < number <= len(lines) else {}


def note(yes):
    """Writes it down and returns its number: its line in the file, which only grows."""
    with open(notes(), "ab+") as f:
        f.write(json.dumps(yes).encode() + b"\n")
        f.flush()
        end = f.tell()   # another session may write right behind it
        f.seek(0)
        return f.read(end).count(b"\n")


def by_reason(found):
    """[(why, the refs it is said of)] of (ref, why): what holds for several stands there once."""
    whose = {}
    for ref, why in found:
        whose.setdefault(why, []).append(ref)
    return [(why, ", ".join(refs)) for why, refs in whose.items()]


def text(answer):
    said = " ".join(answer.said.split())
    more = "".join(f"; {what} {', '.join(refs)}" for what, refs in (
        ("deploy", answer.deploy), ("answered", answer.answered), ("then the steps of", answer.then)) if refs)
    lines = [f'Understood: land {", ".join(answer.yes) or "nothing"}{more}.   Your words: "{said}"']
    lines.append("Lands now, repos side by side:" if answer.lands else "Nothing lands now.")
    name = {landing.url: landing.ref for landing in answer.lands}
    for repo in dict.fromkeys(landing.repo for landing in answer.lands):
        its = [landing for landing in answer.lands if landing.repo == repo]
        together = [landing.ref for landing in its if landing.url in answer.joined]
        steps = [f"{words_for(together)} joined, checked once"] if together else []
        for landing in its:
            if landing.ref not in together:
                lower = [name[url] for url in landing.after]
                once = f" once {words_for(lower)} {'have' if lower[1:] else 'has'} landed" if lower else ""
                steps.append(landing.ref + once)
        lines.append(f"  {repo}: {', then '.join(steps)}")
        lines += [f"    ({one.ref}: {one.at_work}; you named it all the same)" for one in its if one.at_work]
        lines += [f"    ({one.ref}: {one.aside})" for one in its if one.aside]
        lines += [f"    ({one.ref}: after its merge {code(step)}, {'they agreed to it' if yes else 'still to do'})"
                  for one in its for step, yes in one.then.items()]
    for heading, found in (("Asks you first:", answer.asks), ("Can't land now:", answer.cannot)):
        if found:
            lines += [heading, *(f"  {refs}  {why}" for why, refs in by_reason(found))]
    if answer.left:
        lines.append(f'Left out of "the green ones": {"; ".join(f"{refs} ({why})" for why, refs in by_reason(answer.left))}')
    if answer.lands:
        lines.append(f"software-factory land {answer.number}")
    return "\n".join(lines)
