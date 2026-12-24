"""dual-review score and misses: were the reviews right? The answer stands on GitHub already, in what people
replied to each comment. Reads the run folders and one page of comments per PR; writes nothing."""

import json
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from functools import cached_property

import review

NEAR = 5  # lines between two comments that are taken to be about the same code
ANSWERS = ("fixed", "agreed", "declined", "unclear", "no answer")
# What the words of an answer mean. The first one found counts.
CHANGED = r"\b(?:fixed|done|addressed|resolved|updated|renamed|reworded|restored|reverted|added|dropped)\b|\bin [0-9a-f]{7,40}\b"
REFUSED = (r"\bno change|\bnot (?:done|chang|fix|going|doing|acting|a (?:bug|problem)|an issue)|\bwon'?t (?:fix|change|do)|\bkeep(?:ing)?\b|\bdisagree|\bby design|\bintentional"
           r"|\bfalse positive|\bout of scope|\bas is\b|\bI'?ll accept|\brisk\b[^.]*\b(?:small|low)\b|\bchose to\b|\bdeclin")
RIGHT = r"\bagreed?\b|\bgood (?:catch|call|point)|\bconfirmed\b|\blegit\b|\breal\b|\baccurate\b|\byou'?re right|\bfollow[- ]?ups?\b|\bseparate (?:PR|ticket)"


def near(finding, comment):
    return finding["file"] == comment["path"] and any(
        abs(line - (comment["original_line"] or 0)) <= NEAR for line in (finding["line"], finding.get("posting_line") or finding["line"]))


def outcome(comment):
    """What the people on the PR made of a comment: `fixed`, `agreed` (right, but not changed here) or `declined`. It is a guess
    from their words; an answer with none of them is `unclear` and is printed for a person to read."""
    said = " ".join(answer["body"] for answer in comment["answers"])
    if not said:
        return "no answer"
    changed, refused, right = ((match.start() if (match := re.search(pattern, said, re.I)) else len(said)) for pattern in (CHANGED, REFUSED, RIGHT))
    if min(changed, refused, right) == len(said):
        return "unclear"
    if changed < refused:
        return "fixed"
    return "agreed" if right < refused else "declined"


class Review:
    """One run, as far as the score needs it; runs of older versions of this plugin count too."""

    def __init__(self, folder):
        self.dir, self.pr = folder, json.loads((folder / "pr.json").read_text())
        config = dict(line.split("=", 1) for line in (folder / "config.env").read_text().splitlines() if "=" in line)
        peer = config.get("PEER", "codex")
        self.findings = {side: self.read(f"round1/{side}.json").get("findings", []) for side in ("claude", peer)}
        self.models = {"claude": self.model("claude", config["CLAUDE_MODEL"]), peer: self.model(peer, config.get("PEER_MODEL") or config.get("CODEX_MODEL"))}
        self.efforts = {"claude": config["CLAUDE_EFFORT"], peer: config.get("PEER_EFFORT") or config.get("CODEX_EFFORT")}
        text = "".join((folder / name).read_text() for name in ("posted.json", "final.md") if (folder / name).exists())
        self.posted = set(map(int, re.findall(r"pullrequestreview-(\d+)", text)))

    def read(self, name):
        try:
            return json.loads((self.dir / name).read_text())
        except (OSError, ValueError):
            return {}

    def model(self, side, planned):
        """The model that really answered round 1: a stand-in, or what an alias stood for, is named in the raw answer."""
        used = self.read(f"round1/{side}.raw.json").get("modelUsage") or {planned: {}}
        return max(used, key=lambda name: used[name].get("costUSD") or 0)

    def finders(self, comment):
        """The sides that had found what a posted comment says."""
        if (self.dir / "decisions.json").exists():
            run = review.Run(self.dir.name)
            decisions = run.read("decisions.json")
            for row in run.rows():
                texts = [decisions[i].get("comment") for i in row.ids if i in decisions]
                if any(text and text.strip() in comment["body"].replace("\r\n", "\n") for text in texts):
                    return sorted(row.raised)
        return sorted(side for side, findings in self.findings.items() if any(near(f, comment) for f in findings))

    def saw(self, comment):
        """True when the line that a comment is about was in the diff this run read."""
        hunk = [line for line in comment["diff_hunk"].splitlines() if line[1:].strip()]
        return bool(hunk) and hunk[-1] in self.diff

    @cached_property
    def diff(self):
        return set((self.dir / "diff.patch").read_text(errors="replace").splitlines())


def comments(url, author):
    """The comments on the lines of a PR, each with its `answers`: what people replied, but not a bot and not its writer,
    unless that is the PR's author. A colleague may have taken the PR over, so the author's word alone would lose answers."""
    owner_repo, number = re.fullmatch(r"https?://[^/]+/(.+)/pull/(\d+)", url).groups()
    fields = "{id, in_reply_to_id, body, path, original_line, diff_hunk, html_url, created_at, pull_request_review_id, login: .user.login}"
    pages = review.gh("api", "--paginate", f"repos/{owner_repo}/pulls/{number}/comments?per_page=100", "--jq", f".[] | {fields}")
    every = [json.loads(line) for line in pages.splitlines()]
    first = {c["id"]: {**c, "answers": []} for c in every if not c["in_reply_to_id"]}
    for c in every:
        start = first.get(c["in_reply_to_id"])
        if start and not c["login"].endswith("[bot]") and (c["login"] != start["login"] or c["login"] == author):
            start["answers"].append(c)
    return list(first.values())


def read(days, owner_repo=""):
    """[(comment, run)] of what the runs of the last `days` days posted, [(comment, run)] of what they missed, and the runs;
    all of one repository when it is given."""
    oldest = (datetime.now() - timedelta(days=days)).strftime("%Y%m%d-%H%M%S")
    folders = sorted((p.parent for p in review.RUNS.glob("*/final.md") if review.start_time(p.parent) > oldest), key=review.start_time)
    runs = [run for run in map(Review, folders) if f"/{owner_repo}/pull/" in run.pr["url"] or not owner_repo]
    by_pr = defaultdict(list)
    for run in runs:
        by_pr[run.pr["url"]].append(run)
    login = review.me()
    print(f"reading the comments of {len(by_pr)} PRs from GitHub, one call each", flush=True)
    with ThreadPoolExecutor(4) as pool:
        found = dict(zip(by_pr, pool.map(lambda url: comments(url, by_pr[url][0].pr["author"]["login"]), by_pr)))
    posted, missed = [], []
    for url, its_runs in by_pr.items():
        for comment in found[url]:
            if comment["login"] == login:
                run = next((run for run in its_runs if comment["pull_request_review_id"] in run.posted), None)
                if run:
                    posted.append((comment, run))
            elif comment["login"] != its_runs[0].pr["author"]["login"] and outcome(comment) in ("fixed", "agreed"):
                # Fixed before a run started is nothing that run could still find.
                answered = datetime.strptime(comment["answers"][0]["created_at"], "%Y-%m-%dT%H:%M:%S%z").timestamp()
                late = [run for run in its_runs if datetime.strptime(review.start_time(run.dir), "%Y%m%d-%H%M%S").timestamp() < answered and run.saw(comment)]
                if late and not any(near(f, comment) for run in late for findings in run.findings.values() for f in findings):
                    missed.append((comment, late[-1]))
    return posted, missed, runs


def label(comment):
    """(rating, category) as the comment itself gives them."""
    found = re.search(r"\*\*\[([\w -]+)(?: · ([\w-]+))?\]", comment["body"])
    severity, category = found.groups() if found else (None, None)
    return severity if severity in review.LABELS.values() else "other", category or "other"


def line(comment, run):
    """One comment, and the first words of the answer to it."""
    def short(text, size):
        return " ".join(re.sub(r"<!--.*?-->|<[^>]+>|!\[.*?\]\(.*?\)", "", text, flags=re.S).split())[:size]
    answers = " / ".join(short(answer["body"], 200) for answer in comment["answers"])
    return f"- {comment['html_url']} · {comment['path']} · {run.dir.name}\n  {comment['login']}: {short(comment['body'], 300)}\n  answer: {answers}"


def score(days):
    posted, missed, runs = read(days)
    table = defaultdict(Counter)

    def seen(run):
        return [("", "all"), ("month", review.start_time(run.dir)[:6]), *(("model", model) for model in sorted(set(run.models.values())))]

    for comment, run in posted:
        severity, category = label(comment)
        sides = run.finders(comment)
        found_by = "both reviewers" if len(sides) > 1 else f"{'Claude' if sides == ['claude'] else 'the peer'} only" if sides else "not known"
        rows = [*seen(run)[:2], ("rated", severity), ("found by", found_by), ("category", category), *(("model", run.models[side]) for side in sides)]
        for row in rows:
            table[row][outcome(comment)] += 1
    for run in runs:
        for row in seen(run):
            table[row]["reviews"] += 1
    for _, run in missed:
        for row in seen(run):
            table[row]["missed"] += 1
    print(f"""
What became of the {len(posted)} comments posted in {days} days, read from the answers to them. Authors also fix small things to be
polite, so read `fixed` beside `declined` and `missed`: what others found in the same code, an answer confirmed, and no
reviewer had. A comment that both reviewers found counts for both models.
""")
    columns, order = ("reviews", *ANSWERS, "missed"), ("", "month", "model", "found by", "rated", "category")
    print(" " * 34 + "".join(f"{column:>11}" for column in columns))
    for group, name in sorted(table, key=lambda row: (order.index(row[0]), row[1] if row[0] == "month" else "", -sum(table[row].values()), row[1])):
        row = table[group, name]
        print(f"{group:<10}{name:<24}" + "".join(f"{row[c] if row['reviews'] or c in ANSWERS else '':>11}" for c in columns))
    for heading, chosen in (("Declined blockers", [pair for pair in posted if outcome(pair[0]) == "declined" and label(pair[0])[0] == "Blocking"]),
                            ("Other declined comments", [pair for pair in posted if outcome(pair[0]) == "declined" and label(pair[0])[0] != "Blocking"]),
                            ("Answers that no rule could read", [pair for pair in posted if outcome(pair[0]) == "unclear"])):
        print(f"\n## {heading}: {len(chosen)}\n" + "\n".join(line(*pair) for pair in chosen))


def misses(days):
    _, missed, runs = read(days)
    print(f"""
{len(missed)} comments of others beside the {len(runs)} reviews of {days} days. An answer confirmed each one, its line was in the diff we read, and
neither reviewer had a finding near it. This is a list to look at, not a number: some are a matter of taste.
""")
    print("\n".join(line(*pair) for pair in missed))
