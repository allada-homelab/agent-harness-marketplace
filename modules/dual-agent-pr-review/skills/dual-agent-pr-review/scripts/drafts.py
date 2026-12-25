"""The review drafts this tool left on GitHub: which are unsent, whether one may be replaced, and
sending one on the user's word. GitHub keeps at most one draft per person and PR, and shows it only
to its writer, so what it says now is asked there; the run folders say what this tool wrote."""

import json
import re
import subprocess
from collections import defaultdict, namedtuple
from datetime import datetime, timezone
from functools import lru_cache

from areas import MISSED
from base import RUNS, dump, gh, start_time, stop

# The user's word: the event GitHub takes, and the state a review has after it.
WORDS = {"approve": ("APPROVE", "APPROVED"), "comment": ("COMMENT", "COMMENTED"), "changes": ("REQUEST_CHANGES", "CHANGES_REQUESTED")}
SIGNATURE = "/dual-agent-pr-review"  # in the disclosure of every draft this tool leaves
ASK = """repository(owner: "%s", name: "%s") {pullRequest(number: %s) {title state headRefOid reviews(states: PENDING, first: 1) {nodes {
  databaseId url createdAt body commit {oid} comments(first: 100) {totalCount nodes {path originalLine body}}}}}}"""

Draft = namedtuple("Draft", "pr title state head id url created commit body comments")


def parts(pr):
    """(owner, repository, number) of a PR's URL."""
    return re.search(r"([^/]+)/([^/]+)/pull/(\d+)$", pr).groups()


def api(draft):
    return "repos/{}/{}/pulls/{}/reviews/{}".format(*parts(draft.pr), draft.id)


def ask(prs):
    """(the user's unsent draft on each of these PRs that has one, what GitHub did not give). The PRs are URLs."""
    found, unread = [], ""
    for first in range(0, len(prs), 50):
        some = prs[first:first + 50]
        query = " ".join(f"p{n}: " + ASK % parts(pr) for n, pr in enumerate(some))
        # gh fails when GitHub cannot give one of the PRs, and still prints the others.
        done = subprocess.run(["gh", "api", "graphql", "-f", f"query={{{query}}}"], check=False, text=True, capture_output=True)
        try:
            data = json.loads(done.stdout)["data"] or {}
        except (ValueError, KeyError):
            stop(f"gh api graphql: {done.stderr.strip()} {done.stdout.strip()}")
        for n, url in enumerate(some):
            pr = (data.get(f"p{n}") or {}).get("pullRequest")
            if not pr:
                unread += f"GitHub did not give {url}: {done.stderr.strip()}\n"
                continue
            for r in pr["reviews"]["nodes"]:
                comments = [{"path": c["path"], "line": c["originalLine"] or 0, "body": c["body"]} for c in r["comments"]["nodes"]]
                # One this tool cannot see whole never counts as unchanged.
                comments += [{"path": "…", "line": 0, "body": "more comments than GitHub gives at once"}] * (r["comments"]["totalCount"] > len(comments))
                found.append(Draft(url, pr["title"], pr["state"], pr["headRefOid"], r["databaseId"], r["url"], r["createdAt"], r["commit"]["oid"], r["body"], comments))
    return found, unread


def draft_on(pr):
    """The user's unsent draft on one PR, or None."""
    found, unread = ask([pr])
    if unread:
        stop(unread)
    return found[0] if found else None


@lru_cache(None)
def runs():
    """{PR url: its run folders}"""
    folders = defaultdict(list)
    for config in RUNS.glob("*/config.env"):
        folders[json.loads((config.parent / "pr.json").read_text())["url"]].append(config.parent)
    return folders


def words(body, comments):
    """A review's text and places, to compare what this tool wrote with what is on GitHub."""
    def plain(text):
        return text.replace("\r\n", "\n").strip()
    return plain(body), sorted((c["path"], c["line"], plain(c["body"])) for c in comments)


def untouched(draft):
    """True when the draft is, word for word, one that a run folder of its PR holds: written there, or left when GitHub did not delete it."""
    left = [json.loads(path.read_text()) for folder in runs()[draft.pr] for path in (folder / "review.json", folder / "replaced.json") if path.exists()]
    return any(words(review["body"], review["comments"]) == words(draft.body, draft.comments) for review in left)


def ours(draft):
    """True for a draft that this tool left, whatever the user did to it since. The oldest ones have no signature."""
    return SIGNATURE in draft.body or untouched(draft)


def in_the_way(pr):
    """(the user's unsent draft on a PR, why it has to stay): GitHub takes a new one only when it is gone."""
    draft = draft_on(pr)
    if draft and not untouched(draft):
        return draft, f"the user has an unsent draft on this PR, {draft.url}, that they wrote or edited: ask them to send or delete it, then run finish again"
    return draft, None


def remove(draft, folder):
    """Takes a draft off GitHub to make room for the one that this run is about to post and has saved."""
    (folder / "replaced.json").write_text(dump(draft._asdict()))
    # It may be this run's own: cut off from here on, the run has posted nothing.
    for name in ("posted.json", "final.md"):
        (folder / name).unlink(missing_ok=True)
    print(f"Replacing the user's unsent, unchanged draft of {draft.created[:10]}. The old text is in {folder}/replaced.json and the new one in review.json: "
          "if GitHub refuses it, run the same command again.", flush=True)
    gh("api", api(draft), "--method", "DELETE")


def recommend(body, comments):
    """The word to send a review with: something in it should be settled before the merge, or the author decides what to take.
    A review that did not open every file approves nothing."""
    if re.search(r"\*\*\[?(Blocking|Open question)\b", "\n".join([body, *(c["body"] for c in comments)])):
        return "changes"
    return "comment" if MISSED in body else "approve"


def offer(url, body, comments, notes=()):
    """The one line about a draft that the user can answer with a word."""
    word, count = recommend(body, comments), f"{len(comments)} comment{'s' * (len(comments) != 1)}"
    return " · ".join([f"- {url}", *notes, count, f"recommend: {'approve with comments' if comments and word == 'approve' else word}"])


def text(body, comments):
    """A review as the PR will show it."""
    return "\n\n".join([body, *(f"{c['path']}:{c['line']}\n{c['body']}" for c in comments)])


def show():
    """Every unsent draft this tool left, the ones that can still be sent first, oldest first."""
    found, unread = ask(sorted(runs()))
    print(unread, end="")
    left = [draft for draft in found if ours(draft)]
    for draft in sorted(left, key=lambda d: (d.state != "OPEN", d.created)):
        age = (datetime.now(timezone.utc) - datetime.strptime(draft.created, "%Y-%m-%dT%H:%M:%S%z")).days
        notes = [draft.title, f"{age} day{'s' * (age != 1)} old"]
        if draft.state != "OPEN":
            notes.append(draft.state.lower())
        elif draft.head != reviewed(draft)[1]:
            notes.append("the author pushed since")
        print(offer(draft.url, draft.body, draft.comments, notes))
    over = sum(draft.state != "OPEN" for draft in left)
    print(f"{len(left) - over} unsent on open PRs, {over} on closed or merged ones. To send one, only on the user's own word for that PR: "
          f"`dual-review submit <link> {'|'.join(WORDS)}`")


def reviewed(draft):
    """(the run folder that left a draft, the commit it reviewed)."""
    def fits(folder):
        posted, head = folder / "posted.json", json.loads((folder / "pr.json").read_text())["headRefOid"]
        return posted.exists() and json.loads(posted.read_text())["id"] == draft.id, head == draft.commit, start_time(folder), head
    folder = max(runs()[draft.pr], key=fits)
    return folder, fits(folder)[-1]


def same_change(pr, folder):
    """True when the PR's diff still is the reviewed one: the author rebased it or took in the base. A diff does not say how
    a binary file changed, so with one of them it never is."""
    def lines(diff):
        return [line for line in diff.splitlines() if not line.startswith(("index ", "@@ "))]
    now = subprocess.run(["gh", "pr", "diff", pr], check=False, capture_output=True)  # GitHub refuses a very large one
    new, old = lines(now.stdout.decode(errors="replace")), lines((folder / "diff.patch").read_text(errors="replace"))
    return now.returncode == 0 and new == old and not any(line.startswith("Binary files ") for line in new)


def submit(link, word):
    """Sends one draft with the event the user named. The link names the draft, not only the PR: another session may have
    replaced the one the user answered."""
    named = re.fullmatch(r"(https?://\S+/pull/\d+)#pullrequestreview-(\d+)", link)
    if not named or named[1] not in runs():
        stop(f"{link}: give the draft's link, as `dual-review drafts` prints it")
    draft = draft_on(named[1])
    if not draft:
        stop(f"There is no unsent draft on {named[1]}: it was sent or deleted.")
    if str(draft.id) != named[2]:
        stop(f"Nothing was sent: that draft is gone, and {draft.url} is there now. Show the user that one and ask again.")
    if not ours(draft):
        stop(f"The draft {draft.url} is the user's own, not this tool's. They send it on GitHub.")
    by_hand = f"the user can still send or delete it on GitHub, {draft.url}"
    if draft.state != "OPEN":
        stop(f"Nothing was sent: the PR is {draft.state.lower()}. When a comment still matters, {by_hand}")
    folder, commit = reviewed(draft)
    if draft.head != commit and not same_change(draft.pr, folder):
        stop(f"Nothing was sent: the author pushed since the review, {commit[:9]} to {draft.head[:9]}. `dual-review start {draft.pr} --force` reviews the new commit, "
             f"and its `finish` replaces this draft. Or {by_hand}")
    event, state = WORDS[word]
    print(f"Public on {draft.pr} now, as {event}:\n\n{text(draft.body, draft.comments)}\n", flush=True)
    answer = json.loads(gh("api", f"{api(draft)}/events", "--method", "POST", "-f", f"event={event}"))
    (folder / "submitted.json").write_text(dump(answer))
    said, ledger = f"Sent: {answer['state']} {draft.url}, {datetime.now():%Y-%m-%d %H:%M}, on the user's word", folder / "final.md"
    if ledger.exists():  # a run without one is unfinished, and stays so
        with ledger.open("a") as file:
            file.write(said + "\n")
    if answer["state"] != state:
        stop(f"ERROR: GitHub reports the review as {answer['state']}, not {state}. Tell the user now.")
    print(said)
