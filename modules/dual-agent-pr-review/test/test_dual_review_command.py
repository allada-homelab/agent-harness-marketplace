"""`dual-review` from the first command to the draft: real git, real dual_review.sh, and stubs for the
reviewers and GitHub. It posts in the user's name, so every reason not to post has a case here."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[1]
URL = "https://example.test/acme/shop/pull/7"

# A reviewer: its answer to a round is a file named after the round and the side.
CLAUDE = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
if sys.argv[1:] == ["auth", "status"]:
    sys.exit(print('{"loggedIn": true}'))
prompt, model = sys.argv[2], sys.argv[sys.argv.index("--model") + 1]
side = "sonnet" if "sonnet" in model else "opus"
name = "round2" if "## Round 2 of 3" in prompt else "round3" if "## Round 3 of 3" in prompt else "comments" if "PC-1" in prompt else "round1"
path = Path(os.environ["ANSWERS"]) / f"{name}-{side}.json"
if not path.exists():
    sys.exit(f"no {path.name}")
print(json.dumps({"num_turns": 9, "permission_denials": [], "structured_output": json.loads(path.read_text())}))
'''

# GitHub, from the files in $GH: `reviews.json` holds the PR's sent reviews, `drafts.json` the user's unsent ones by PR
# number, at most one each, and `posted.json` the last one that came in. `calls.txt` lists what changed something.
# `pr7.json` and so on say what is different for another PR than 7, and `list.json` holds the open ones.
GH = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys
from pathlib import Path
root, args = Path(os.environ["GH"]), sys.argv[1:]
drafts = json.loads((root / "drafts.json").read_text())
def change(what):
    (root / "drafts.json").write_text(json.dumps(drafts))
    with (root / "calls.txt").open("a") as file: file.write(what + "\n")
def show(value):
    jq = next((args[i + 1] for i, a in enumerate(args) if a in ("--jq", "-q")), ".")
    subprocess.run(["jq", "-rc", jq], input=json.dumps(value), text=True, check=True)
def find(path):
    number, i = re.search(r"pulls/(\d+)/reviews/(\d+)", path).groups()
    if number not in drafts or str(drafts[number]["databaseId"]) != i: sys.exit("HTTP 404")
    return number
if args[:2] == ["pr", "view"]:
    more = root / f"pr{args[2].rpartition('/')[2]}.json"
    if "--repo" in args and "acme/shop" not in args: more = root / (args[args.index("--repo") + 1].replace("/", "-") + f"-{args[2]}.json")
    if "--repo" in args and "acme/shop" not in args and not more.exists(): sys.exit("no pull request")
    show({**json.loads((root / "pr.json").read_text()), **(json.loads(more.read_text()) if more.exists() else {})})
elif args[:2] == ["pr", "list"] and (root / "list.json").exists():
    flag, key = ("--base", "baseRefName") if "--base" in args else ("--head", "headRefName") if "--head" in args else (None, None)
    show([pr for pr in json.loads((root / "list.json").read_text()) if flag and pr[key] == args[args.index(flag) + 1]])
elif args[:2] == ["pr", "diff"]: sys.exit(subprocess.run(["git", "-C", str(root / "../origin"), "diff", "--src-prefix=a/", "--dst-prefix=b/", "--inter-hunk-context=0", "main...refs/pull/7/head"]).returncode)
elif args[:2] == ["repo", "view"]: show({"defaultBranchRef": {"name": "main"}})
elif args[:2] == ["api", "user"]: show({"login": "me"})
elif args[:2] == ["api", "graphql"]:
    if (root / "refuse").exists(): sys.exit("rate limit")
    if "PENDING" in args[-1]:
        pr, data = json.loads((root / "pr.json").read_text()), {}
        for alias, number in re.findall(r"(p\d+): .*?number: (\d+)", args[-1]):
            nodes = [drafts[number]] if number in drafts else []
            more = json.loads((root / f"pr{number}.json").read_text()) if number != "7" else {}
            given = more is not None and not (root / "hide").exists()
            data[alias] = {"pullRequest": {**pr, **more, "reviews": {"nodes": nodes}} if given else None}
        print(json.dumps({"data": data}))
        sys.exit("gh: Could not resolve" if any(v["pullRequest"] is None for v in data.values()) else 0)
    show(json.loads((root / "comments.json").read_text()))
elif args[0] == "api" and "DELETE" in args:
    if (root / "keep").exists(): sys.exit("HTTP 502")
    drafts.pop(find(args[1]))
    change("deleted")
elif args[0] == "api" and args[1].endswith("/events"):
    draft, event = drafts.pop(find(args[1])), args[-1].partition("event=")[2]
    change(f"sent {event}")
    show({"id": draft["databaseId"], "body": draft["body"], "html_url": draft["url"],
          "state": os.environ.get("GH_STATE") or {"APPROVE": "APPROVED", "COMMENT": "COMMENTED", "REQUEST_CHANGES": "CHANGES_REQUESTED"}[event]})
elif args[0] == "api" and "--method" in args:
    if "7" in drafts: sys.exit("HTTP 422: User can only have one pending review per pull request")
    if (root / "down").exists(): sys.exit("HTTP 502")
    sent = json.loads(Path(args[args.index("--input") + 1]).read_text())
    (root / "posted.json").write_text(json.dumps(sent))
    # A draft has a new id each time: 5, then 6 and so on.
    i = 5 + ((root / "calls.txt").read_text().count("posted") if (root / "calls.txt").exists() else 0)
    state, url = {None: os.environ.get("GH_STATE", "PENDING"), "APPROVE": "APPROVED"}[sent.get("event")], f"https://example.test/acme/shop/pull/7#pullrequestreview-{i}"
    if state == "PENDING":
        drafts["7"] = {"databaseId": i, "url": url, "createdAt": "2026-01-01T00:00:00Z", "body": sent["body"], "commit": {"oid": sent["commit_id"]},
                       "comments": {"totalCount": len(sent["comments"]), "nodes": [{"path": c["path"], "originalLine": c["line"], "body": c["body"]} for c in sent["comments"]]}}
    change("posted")
    show({"id": i, "state": state, "html_url": url})
elif args[0] == "api" and args[-3].endswith("/reviews"): show(json.loads((root / "reviews.json").read_text()))
elif args[0] in ("api", "pr"): show([])
'''

OLDER = "0" * 40  # a commit of the PR before the reviewed one


def finding(i, severity="blocking", line=1, action=None, **more):
    return {"id": i, "title": f"title {i}", "severity": severity, "category": "correctness", "file": "app.txt", "line": line,
            "action": action or ("fix-before-merge" if severity == "blocking" else "fix-later"), "posting_line": line, "claim": f"claim {i}",
            "impact": "everyone", "failure_scenario": "always", "evidence": "app.txt:1", "suggested_fix": "undo it", **more}


def verdict(i, word, severity, reasoning="because"):
    return {"finding_id": i, "verdict": word, "severity": severity, "reasoning": reasoning, "evidence": "app.txt:1 says so"}


def comment(body="this is wrong"):
    nodes = [{"author": {"login": "ann", "__typename": "User"}, "body": body, "url": "https://example.test/c1", "createdAt": "2026-01-01"}]
    return {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": []}, "reviews": {"nodes": []}, "comments": {"nodes": nodes}}}}}


class World:
    """A repository with PR 7, two reviewers, GitHub, and the folder the runs go to."""

    def __init__(self, root):
        self.root = root
        for name in ("bin", "answers", "gh", "home", "runs"):
            (root / name).mkdir()
        for name, text in (("claude", CLAUDE), ("gh", GH)):
            (root / "bin" / name).write_text(text)
            (root / "bin" / name).chmod(0o755)
        self.env = {**os.environ, "PATH": f"{MODULE / 'bin'}:{root / 'bin'}:{os.environ['PATH']}", "HOME": str(root / "home"), "GIT_CONFIG_NOSYSTEM": "1",
                    "ANSWERS": str(root / "answers"), "GH": str(root / "gh"), "DUAL_REVIEW_RUNS": str(root / "runs"),
                    "DUAL_REVIEW_WORKTREES": str(root / "wt")}
        # GIT_CONFIG_GLOBAL: `git config --global` would write to the file it names.
        for name in ("XDG_CONFIG_HOME", "GIT_CONFIG_GLOBAL", "CLAUDE_CONFIG_DIR", "DUAL_REVIEW_PEER", "DUAL_REVIEW_CONFIG"):
            self.env.pop(name, None)
        self.settings('order = ["opus", "sonnet"]')
        self.first_env = dict(self.env)
        self.git("config", "--global", "user.email", "t@example.test")
        self.git("config", "--global", "user.name", "t")
        self.git("init", "-q", "-b", "main", str(root / "origin"))
        self.commit("".join(f"{n}\n" for n in range(1, 41)))
        self.git("-C", str(root / "origin"), "checkout", "-q", "-b", "feature")
        self.push("one\n" + "".join(f"{n}\n" for n in range(2, 40)) + "last\n")  # lines 1 to 4 and 37 to 40 of the diff
        self.git("clone", "-q", str(root / "origin"), str(root / "work"))
        self.reviews([])
        self.write("gh/drafts.json", {})
        self.write("gh/comments.json", comment())
        self.answer("comments", assessments=[{"comment_id": "PC-1", "verdict": "NOT_A_CLAIM", "severity": "none", "overlaps_finding": "",
                                             "reasoning": "praise", "evidence": ""}], notes="")

    def settings(self, text, file="user.toml", version="version = 1"):
        folder = self.root / "home/.config/dual-review"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / file).write_text(f"{version}\n{text}\n")

    def git(self, *args):
        return subprocess.run(["git", *args], env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, text, name="app.txt"):
        origin = str(self.root / "origin")
        (self.root / "origin" / name).write_text(text)
        self.git("-C", origin, "add", "-A")
        self.git("-C", origin, "commit", "-qm", "x")
        return self.git("-C", origin, "rev-parse", "HEAD")

    def push(self, text, name="app.txt"):
        """A commit on the PR."""
        head = self.commit(text, name)
        self.git("-C", str(self.root / "origin"), "update-ref", "refs/pull/7/head", head)
        self.pull(headRefOid=head)

    def pull(self, **more):
        path = self.root / "gh/pr.json"
        old = json.loads(path.read_text()) if path.exists() else {
            "number": 7, "title": "t", "url": URL, "author": {"login": "ann"}, "baseRefName": "main", "baseRefOid": "", "headRefName": "feature",
            "body": "", "additions": 1, "deletions": 1, "changedFiles": 1, "files": [{"path": "app.txt"}], "isCrossRepository": False, "state": "OPEN"}
        self.write("gh/pr.json", {**old, **more})

    def write(self, name, value):
        (self.root / name).write_text(json.dumps(value))

    def answer(self, name, sides=("opus", "sonnet"), **value):
        for side in sides:
            self.write(f"answers/{name}-{side}.json", value)

    def found(self, opus=(), sonnet=()):
        self.answer("round1", ["opus"], summary="s", findings=list(opus))
        self.answer("round1", ["sonnet"], summary="s", findings=list(sonnet))

    def argue(self, number, side, *verdicts, withdrawn=()):
        self.answer(f"round{number}", [side], verdicts=list(verdicts), withdrawn=list(withdrawn), notes="")

    def reviews(self, reviews):
        """Each is (login, state, time) and the commit it is for, when that is not the PR's head."""
        self.write("gh/reviews.json", [{"state": s, "html_url": f"https://example.test/r{i}", "submitted_at": at, "user": {"login": who},
                                        "commit_id": commit[0] if commit else json.loads((self.root / "gh/pr.json").read_text())["headRefOid"]}
                                       for i, (who, s, at, *commit) in enumerate(reviews)])

    def call(self, *args, rc=0, cwd="work", **env):
        done = subprocess.run(["dual-review", *map(str, args)], env={**self.env, **env}, cwd=self.root / cwd, capture_output=True, text=True, check=False)
        assert done.returncode == rc, done.stdout + done.stderr
        return done.stdout + done.stderr

    @property
    def run(self):
        return max((self.root / "runs").iterdir())

    def checkout(self, run):
        """Where the reviewers of a run read the code."""
        return Path(re.search(r"^WORKTREE=(.+)$", (run / "config.env").read_text(), re.M)[1])

    def pairs(self, *same, **more):
        (self.run / "pairs.json").write_text(json.dumps({"same": same, **more}))

    def decide(self, **decisions):
        (self.run / "decisions.json").write_text(json.dumps(decisions))

    @property
    def posted(self):
        path = self.root / "gh/posted.json"
        return json.loads(path.read_text()) if path.exists() else None

    @property
    def drafts(self):
        """The user's unsent drafts on GitHub, by PR number."""
        return json.loads((self.root / "gh/drafts.json").read_text())

    @property
    def calls(self):
        """What changed something on GitHub, in order."""
        path = self.root / "gh/calls.txt"
        return path.read_text().split("\n")[:-1] if path.exists() else []

    @property
    def ledger(self):
        path = self.run / "final.md"
        return path.read_text() if path.exists() else None


def blocking(word="blocking", **more):
    return {"as": word, "why": "read app.txt:1", "comment": "This breaks.", **more}


@pytest.fixture(scope="module")
def saved(tmp_path_factory):
    """Two states built once, for each test to copy back to the one path that is written into them."""
    root = tmp_path_factory.mktemp("world")
    (root / "w").mkdir()
    world = World(root / "w")
    shutil.copytree(world.root, root / "before", symlinks=True)
    world.found([finding("A-1")])
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"))
    world.call("start", URL)
    world.decide(**{"A-1": blocking()})
    shutil.copytree(world.root, root / "decided", symlinks=True)
    return world


def back_to(world, state):
    shutil.rmtree(world.root)
    shutil.copytree(world.root.with_name(state), world.root, symlinks=True)
    world.env = dict(world.first_env)  # a test may have changed it
    return world


@pytest.fixture
def world(saved):
    """A PR nobody reviewed yet."""
    return back_to(saved, "before")


@pytest.fixture
def decided(saved):
    """One blocker of Claude's that the peer confirmed, and the judge's decision on it."""
    return back_to(saved, "decided")


# ── from the PR to the ledger ──
def test_a_review_stops_only_where_a_judgment_is_needed(world):
    world.found([finding("A-1"), finding("A-2", line=2), finding("A-3", "non-blocking"), finding("A-4", line=40)], [finding("B-1", "non-blocking")])
    out = world.call("start", URL, "--task", "look at the first line")
    assert "the user's own" not in out
    assert "which findings are the same?" in out and "claim A-2" in out and "claim B-1" in out
    assert "look at the first line" in (world.run / "round1/opus.prompt.md").read_text()
    assert "reviewers: opus (opus/medium) and sonnet (sonnet/high), both of one model family, which is weaker evidence than two\n" in out

    world.pairs(["A-1", "B-1"])
    world.argue(2, "sonnet", verdict("A-1", "REVISE", "non-blocking", "only on Mondays"), verdict("A-2", "CONFIRM", "blocking"),
                verdict("A-4", "REJECT", "none"))
    world.argue(3, "opus", verdict("A-1", "CONFIRM", "blocking", "every day"), withdrawn=["A-4"])
    out = world.call("next", world.run.name)
    asked = (world.run / "round2/sonnet.prompt.md").read_text()
    assert "- A-1: the same defect as your B-1. The other reviewer rated it blocking, you rated yours non-blocking" in asked
    assert "- A-2: the other reviewer rated it blocking and would fix it before the merge. You did not report it." in asked
    assert "A-3" not in asked, "a minor finding is not argued"
    assert "You are **Reviewer B**" in asked and "{{" not in asked
    assert not (world.run / "round2/opus.prompt.md").exists()
    answer = (world.run / "round3/opus.prompt.md").read_text()
    assert "- A-1: you rated it blocking, the other reviewer non-blocking." in answer and "only on Mondays" in answer
    assert "A-2" not in answer.split("### Docket")[1], "a settled one is not argued again"
    assert "### A-1 = B-1 · blocking, disputed" in out and "every day" in out
    assert "You may write: unresolved, needs-check, author-deferred" in out
    assert "### A-3 · non-blocking, not cross-checked" in out
    assert "### A-4 · none, withdrawn: title A-4" in out and "claim A-4" not in out
    assert (world.run / "venn.md").read_text().startswith("## AGREED\n- A-1 = B-1 · app.txt:1 · opus blocking / sonnet non-blocking")

    world.decide(**{"B-1": blocking("unresolved"), "A-2": blocking(at="app.txt:3", title="better title"), "A-3": {"as": "nit", "why": "taste"},
                    "notes": ["OLD-1 is fixed"], "body": ["Read all of it."]})
    out = world.call("finish", world.run)
    ledger = world.ledger.splitlines()
    assert ledger[0] == "reviewers: opus (opus/medium) and sonnet (sonnet/high), both of one model family, which is weaker evidence than two"
    assert "- A-2 · app.txt:2 · blocking · fix-before-merge · blocking · opus only, confirmed — better title. read app.txt:1" in ledger
    assert "- A-1 = B-1 · app.txt:1 · opus blocking / sonnet non-blocking · fix-before-merge · unresolved · both — title A-1. read app.txt:1" in ledger
    assert "- A-3 · app.txt:1 · non-blocking · fix-later · nit · opus only, not cross-checked — title A-3. taste" in ledger
    assert "- A-4 · app.txt:40 · blocking · fix-before-merge · withdrawn · opus only, withdrawn — title A-4. nobody holds on to it" in ledger
    assert "- OLD-1 is fixed" in ledger
    assert ledger[-1] == f"Posted: PENDING review {URL}#pullrequestreview-5 (id 5), 2 comment(s)"
    assert "recommend: changes" in out
    assert not list((world.root / "wt").rglob("app.txt")), "the review worktree is removed"

    review = world.posted
    assert review["commit_id"] == json.loads((world.root / "gh/pr.json").read_text())["headRefOid"]
    assert [(c["path"], c["line"], c["side"]) for c in review["comments"]] == [("app.txt", 3, "RIGHT"), ("app.txt", 1, "RIGHT")]
    assert review["comments"][0]["body"] == "[AI-Review] **[Blocking · correctness]** This breaks.\n\nThe defect is at `app.txt:2`."
    assert review["comments"][1]["body"].startswith("[AI-Review] **[Open question · correctness]**")
    assert review["body"] == """1 blocking, 1 open question. Details are in the inline comments.
Read all of it.

- **Blocking:** better title (`app.txt:3`)
- **Open question:** title A-1 (`app.txt:1`)

> This review was drafted automatically by [@me](https://github.com/me)'s `/dual-agent-pr-review` — two AI reviewers of one model family, \
which is weaker evidence than two; what should be fixed before the merge was argued between them, and every finding was checked against the code."""


def test_a_clean_review_is_one_step(world):
    world.found()
    out = world.call("start", URL)
    assert "No reviewer found anything" in out and (world.run / "venn.md").exists()
    assert "one to three lines" in world.call("finish", world.run, rc=1)
    world.decide(body=["The first line is right (app.txt:1)."])
    assert "recommend: approve\n" in world.call("finish", world.run)
    assert world.posted["body"].startswith("LGTM. Dual review found no issues.\n\n- The first line is right (app.txt:1).\n\n> This review was drafted")
    assert world.posted["comments"] == []
    assert "checked against the code" not in world.posted["body"]


def test_a_reviewer_that_failed_is_run_again_alone(world):
    world.found([finding("A-1", "non-blocking")])
    (world.root / "answers/round1-sonnet.json").unlink()
    out = world.call("start", URL, rc=1)
    assert "A reviewer has no result" in out and "--without sonnet`" in out
    assert "The review is not that far" in world.call("finish", world.run, rc=1)
    (world.run / "round1/sonnet.status").unlink()  # as a run does when it starts
    (world.run / "round1/run.pid").write_text(str(os.getpid()))
    out = world.call("next", world.run, rc=1)
    assert "Another session is running this round" in out and "--without" not in out
    (world.run / "round1/run.pid").unlink()
    world.answer("round1", ["sonnet"], summary="s", findings=[])
    (world.root / "answers/round1-opus.json").unlink()
    assert "decide" in world.call("next", world.run)
    assert (world.run / "round1/opus.status").read_text().startswith("ok")


def test_going_on_without_a_reviewer_is_the_users_choice_and_said(world):
    world.found([finding("A-1"), finding("A-2", "non-blocking")])
    (world.root / "answers/round1-sonnet.json").unlink()
    world.call("start", URL, rc=1)
    out = world.call("next", world.run, "--without", "sonnet")
    assert "### A-1 · blocking, not cross-checked" in out and "You may write: blocking, unresolved" in out, "nobody is left to argue with it"
    world.decide(**{"A-1": blocking(), "A-2": blocking("non-blocking")})
    world.call("finish", world.run)
    assert "WITHOUT sonnet: the user chose so. It answered nothing." in world.ledger
    assert "— one AI reviewer, and every finding" in world.posted["body"]


def test_what_a_reviewer_said_still_counts_when_the_user_goes_on_without_it(world):
    world.found([finding("A-1", "non-blocking")], [finding("B-1"), finding("B-2", line=2)])
    world.call("start", URL)
    world.pairs(["A-1", "B-1"])
    out = world.call("next", world.run, rc=1)
    assert "A reviewer has no result" in out and "--without opus`" in out
    world.argue(2, "opus", verdict("A-1", "REVISE", "non-blocking"), verdict("B-2", "REJECT", "none"))
    assert "--without sonnet`" in world.call("next", world.run, rc=1)
    out = world.call("next", world.run, "--without", "sonnet")
    assert "### A-1 = B-1 · blocking, disputed" in out and "### B-2 · blocking, disputed" in out
    world.decide()
    assert "B-2: no decision" in world.call("finish", world.run, rc=1)
    world.decide(**{"B-1": blocking("unresolved"), "B-2": blocking("unresolved")})
    world.call("finish", world.run)
    assert "WITHOUT sonnet: the user chose so. It answered round1, comments_round." in world.ledger
    assert "weaker evidence than two, and every finding" in world.posted["body"], "it was not argued to the end"
    assert "sonnet is not one of two reviewers that are at work: opus" in world.call("next", world.run, "--without", "sonnet", rc=1)


def test_the_comments_on_the_pr_are_judged_beside_round_2(world):
    world.found([finding("A-1")])
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"))
    world.answer("comments", ["opus"], assessments=[{"comment_id": "PC-1", "verdict": "VALID", "severity": "blocking", "overlaps_finding": "A-1",
                                                       "reasoning": "true", "evidence": "app.txt:1"}], notes="")
    out = world.call("start", URL)
    assert "running round2 and comments_round" in out
    assert "### PC-1 · ann · https://example.test/c1" in out and "opus: VALID blocking, the same as A-1. true" in out
    world.decide(**{"A-1": blocking(thread="https://example.test/c1")}, body=["The rest is fine."])
    assert "recommend: changes" in world.call("finish", world.run)
    assert world.posted["comments"] == []
    assert world.posted["body"].startswith("Nothing new, but not settled yet:\n\n- **Blocking**, already raised in https://example.test/c1: title A-1\n- The rest is fine.\n")
    assert "Not posted: https://example.test/c1 says it already." in world.ledger


def test_a_failed_comment_round_does_not_hold_up_the_review(world):
    world.found()
    (world.root / "answers/comments-opus.json").unlink()
    (world.root / "answers/comments-sonnet.json").unlink()
    out = world.call("start", URL)
    assert "comments_round opus: failed" in out and "No reviewer judged it." in out
    assert "## Your step: finish" in out


def test_a_re_review_asks_about_old_blockers_nobody_named(decided):
    decided.call("finish", decided.run)
    (decided.root / "gh/posted.json").unlink()
    old = decided.run
    old.rename(old.with_name(re.sub(r"\d{8}-\d{6}", "20260101-000000", old.name)))
    decided.push("one\n" + "".join(f"{n}\n" for n in range(2, 40)) + "forty\n")
    decided.found()
    out = decided.call("start", URL)
    assert "This is a re-review" in out and "which findings are the same?" in out
    decided.pairs(carried=[{"id": "OLD-1", "file": "app.txt", "line": 1, "title": "old", "claim": "it breaks"}])
    decided.argue(2, "opus", verdict("OLD-1", "CONFIRM", "blocking"))
    decided.argue(2, "sonnet", verdict("OLD-1", "REJECT", "none", "the guard is back"))
    decided.argue(3, "opus", verdict("OLD-1", "CONFIRM", "blocking"))
    out = decided.call("next", decided.run)
    asked = (decided.run / "round2/opus.prompt.md").read_text()
    assert "nobody reported this time. Is it still there?" in asked and "it breaks" in asked
    asked = (decided.run / "round3/opus.prompt.md").read_text()
    assert "- OLD-1: you rated it blocking, the other reviewer none." in asked and "it breaks" in asked and "the guard is back" in asked
    assert "### OLD-1 · blocking, disputed" in out
    decided.decide(**{"OLD-1": blocking("unresolved")})
    decided.call("finish", decided.run)
    assert "- OLD-1 · app.txt:1 · blocking · fix-before-merge · unresolved · last review only, disputed — old. read app.txt:1" in decided.ledger
    assert len(decided.posted["comments"]) == 1


def test_a_commit_reviewed_before_shows_the_old_result(decided):
    decided.call("finish", decided.run)
    assert "ALREADY REVIEWED" in decided.call("start", URL, rc=3)


def test_the_reserve_does_not_speak_for_codex(world):
    """Codex reads only first reviews, so the reserve answers round 2; what it gives up of Codex's goes to Codex."""
    world.settings('order = ["opus", "codex", "sonnet"]\n[reviewer.codex]\nmin_lines = 0')
    world.env["CODEX_BIN"] = str(world.root / "bin/codex")
    (world.root / "bin/codex").write_text(r'''#!/usr/bin/env bash
[[ "$1" != app-server ]] || exit 1
[[ "$1" == exec ]] || exit 0
while [[ $# -gt 0 ]]; do [[ "$1" == --output-last-message ]] && out="$2"; shift; done
printf 'exec\n/bin/bash -lc "sed -n 1,9p app.txt" in /wt\n succeeded in 3ms:\n' >&2
if [[ "$out" == */round1/* ]]; then cp "$ANSWERS/codex-1.json" "$out"; else cp "$ANSWERS/codex-3.json" "$out"; fi
''')
    (world.root / "bin/codex").chmod(0o755)
    world.found([finding("A-1")])
    world.write("answers/codex-1.json", {"summary": "s", "findings": [finding("B-1", line=2)]})
    world.write("answers/codex-3.json", {"verdicts": [verdict("B-1", "CONFIRM", "blocking", "I stand by it")], "withdrawn": [], "notes": ""})
    world.argue(2, "opus", verdict("B-1", "CONFIRM", "blocking"))
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"), withdrawn=["B-1"])
    world.call("start", URL)
    world.pairs()
    out = world.call("next", world.run)
    asked = (world.run / "round3/codex.prompt.md").read_text()
    assert "- B-1: you rated it blocking. Another model that answered in your place gave it up." in asked and "withdrawn without a reason" in asked
    assert "Round 3, codex: CONFIRM blocking. I stand by it" in out
    assert "### B-1 · blocking, confirmed" in out
    world.decide(**{"A-1": blocking(), "B-1": blocking()})
    world.call("finish", world.run)
    assert "two AI reviewers of different model families; what should be fixed before the merge was argued with the help of a third model" in world.posted["body"]
    assert "sonnet (sonnet/high) takes over from one that runs out of quota" in world.ledger
    assert "round2: codex ok — by sonnet, sonnet/high: codex runs only round1 and round3" in world.ledger


# ── what the judge may write ──
@pytest.mark.parametrize("decisions, complaint", [
    ({}, "A-1: no decision"),
    ({"A-1": blocking(), "A-9": blocking()}, "A-9: not a finding of this run"),
    ({"A-1": blocking("non-blocking")}, "\"as\" is 'non-blocking', but it ended confirmed and blocking"),
    ({"A-1": blocking(why="")}, "\"why\" is empty"),
    ({"A-1": blocking(comment="")}, "\"comment\" is empty"),
    ({"A-1": blocking("dropped-by-judge")}, "\"body\" needs one to three lines"),
    ({"A-1": blocking(at="app.txt:30")}, "A-1: not a changed line"),
    ({"A-1": "blocking"}, "A-1: an entry looks like"),
    ({"A-1": blocking(), "body": "Read it."}, "\"body\" is a list of lines"),
    ({"A-1": blocking(), "notes": None}, "\"notes\" is a list of lines"),
])
def test_finish_refuses(decided, decisions, complaint):
    decided.decide(**decisions)
    assert complaint in decided.call("finish", decided.run, rc=1)
    assert decided.posted is None and decided.ledger is None


def test_pairs_must_name_findings_of_the_run(world):
    world.found([finding("A-1")], [finding("B-1")])
    world.call("start", URL)
    assert "You may write" not in world.call("show", world.run), "nothing was argued yet"
    world.pairs(["A-1", "B-7"])
    assert "not a finding of this run, or named twice: B-7" in world.call("next", world.run, rc=1)
    world.pairs(["A-1", "B-1"], carried=[{"id": "A-1", "file": "app.txt", "line": 1, "title": "old", "claim": "c"}])
    assert "a carried finding needs an id OLD-<n>" in world.call("next", world.run, rc=1)


@pytest.mark.parametrize("line, file, spot", [(6, "app.txt", 4), (30, "app.txt", 37), (1, "other.txt", None)])
def test_a_finding_off_the_diff_goes_on_the_nearest_changed_line_and_says_so(decided, line, file, spot):
    (decided.run / "round1/opus.json").write_text(json.dumps({"summary": "s", "findings": [finding("A-1", line=line, file=file, posting_line=0)]}))
    if spot is None:
        assert "add \"at\"" in decided.call("finish", decided.run, rc=1)
        return
    decided.call("finish", decided.run)
    assert decided.posted["comments"][0]["line"] == spot
    assert f"The defect is at `app.txt:{line}`." in decided.posted["comments"][0]["body"]


# ── when nothing may be posted ──
def test_nothing_is_ever_published(decided):
    decided.call("finish", decided.run)
    assert "event" not in decided.posted


def test_a_review_that_is_not_a_draft_is_an_alarm(decided):
    assert "ERROR: GitHub reports the review as COMMENTED" in decided.call("finish", decided.run, rc=1, GH_STATE="COMMENTED")


def test_the_users_own_pr_gets_a_fix_list(decided):
    pr = json.loads((decided.run / "pr.json").read_text())
    (decided.run / "pr.json").write_text(json.dumps({**pr, "author": {"login": "me"}}))
    assert "The PR is the user's own" in decided.call("next", decided.run)
    decided.decide(**{"A-1": blocking(comment="")})
    out = decided.call("finish", decided.run)
    assert "Offer the user this fix list" in out and "- **Blocking** app.txt:1: title A-1\n  undo it" in out
    assert decided.posted is None and "Posted: nothing: it is the user's own PR" in decided.ledger


def test_the_fix_list_holds_what_a_comment_says_already(decided):
    decided.pull(author={"login": "me"})
    shutil.copy(decided.root / "gh/pr.json", decided.run / "pr.json")
    decided.decide(**{"A-1": blocking(thread="https://example.test/c1")})
    out = decided.call("finish", decided.run)
    assert "- **Blocking** app.txt:1: title A-1" in out and "Nothing to fix" not in out


def test_the_fix_list_leaves_out_what_the_user_did(world):
    world.pull(author={"login": "me"})
    world.found([finding("A-1"), finding("A-2", line=2)])
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"), verdict("A-2", "CONFIRM", "blocking"))
    world.call("start", URL)
    world.decide(**{"A-1": blocking(), "A-2": blocking()})
    fixes = world.call("finish", world.run, "--post", "A-1").partition("Offer the user")[2]
    assert "title A-1" in fixes and "title A-2" not in fixes and "Not posted: the user left it out." in world.ledger


def test_no_post_shows_the_draft_until_the_user_asks_for_it(world):
    world.found([finding("A-1"), finding("A-2", line=2)])
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"), verdict("A-2", "CONFIRM", "blocking"))
    assert "posts nothing: the user said so" in world.call("start", URL, "--no-post")
    world.decide(**{"A-1": blocking(), "A-2": blocking()})
    out = world.call("finish", world.run)
    assert "The draft:\n2 blocking." in out and "app.txt:2\n[AI-Review]" in out
    assert world.posted is None and "Posted: nothing: the user asked for no post" in world.ledger
    assert "not a finding that goes on the PR: A-7" in world.call("finish", world.run, "--post", "A-7", rc=1)
    assert world.posted is None, "a typo must not post a clean bill"
    world.call("finish", world.run, "--post", "A-2")
    assert [c["line"] for c in world.posted["comments"]] == [2]
    assert "A-1 · app.txt:1 · blocking · fix-before-merge · blocking · opus only, confirmed — title A-1. read app.txt:1 Not posted: the user left it out." in world.ledger


def test_finish_can_be_told_to_post_nothing_and_remembers_it(decided):
    decided.call("finish", decided.run, "--no-post")
    decided.call("finish", decided.run)
    assert decided.posted is None
    decided.call("finish", decided.run, "--post")
    assert decided.posted


def test_a_second_finish_does_not_post_twice(decided):
    decided.call("finish", decided.run)
    (decided.root / "gh/posted.json").unlink()
    for flags in ([], ["--no-post"]):
        assert "It is posted already, https://example.test/acme/shop/pull/7#pullrequestreview-5" in decided.call("finish", decided.run, *flags, rc=1)
    assert decided.posted is None and "Posted: PENDING review" in decided.ledger
    decided.call("finish", decided.run, "--post")
    assert decided.posted, "the user deleted it and wants it back"


def test_a_run_cut_off_after_the_post_gets_its_ledger(decided):
    decided.call("finish", decided.run)
    (decided.root / "gh/posted.json").unlink()
    (decided.run / "final.md").unlink()
    decided.call("finish", decided.run)
    assert decided.posted is None and decided.ledger.endswith("#pullrequestreview-5 (id 5), 1 comment(s)\n")


@pytest.mark.parametrize("state", ["MERGED", "CLOSED"])
@pytest.mark.parametrize("post", [[], ["--post"]], ids=["", "also when asked for"])
def test_a_pr_that_is_over_gets_nothing(decided, state, post):
    decided.pull(state=state)
    decided.call("finish", decided.run, *post)
    assert decided.posted is None and f"the PR is {state.lower()}" in decided.ledger


@pytest.mark.parametrize("review, reason", [
    (("me", "APPROVED", "2020-01-01T00:00:00Z"), "already approved this commit"),
    (("me", "COMMENTED", "2099-01-01T00:00:00Z"), "posted another review since this one started, https://example.test/r0"),
])
def test_a_review_of_the_users_that_stands_in_the_way(decided, review, reason):
    decided.reviews([review])
    assert reason in decided.call("finish", decided.run)
    assert decided.posted is None and reason in decided.ledger


def test_an_approval_of_an_older_commit_does_not_hold_the_draft_back(decided):
    decided.reviews([("me", "APPROVED", "2020-01-01T00:00:00Z", OLDER)])
    assert "Only the user sees this draft." in decided.call("finish", decided.run)
    assert decided.calls == ["posted"] and "Posted: PENDING review" in decided.ledger


def test_an_approval_of_another_commit_during_the_run_is_asked_about(decided):
    decided.reviews([("me", "APPROVED", "2099-01-01T00:00:00Z", OLDER)])
    assert "posted another review since this one started" in decided.call("finish", decided.run)
    assert decided.posted is None


def test_the_user_may_want_the_draft_after_an_approval_of_another_commit(decided):
    decided.reviews([("me", "APPROVED", "2099-01-01T00:00:00Z", OLDER)])
    decided.call("finish", decided.run, "--post")
    assert decided.posted


def test_the_latest_approval_counts(decided):
    decided.reviews([("me", "APPROVED", "2020-01-01T00:00:00Z", OLDER), ("me", "APPROVED", "2020-01-02T00:00:00Z")])
    assert "already approved this commit" in decided.call("finish", decided.run)
    assert decided.posted is None


def test_an_approval_before_the_latest_does_not_count(decided):
    decided.reviews([("me", "APPROVED", "2020-01-01T00:00:00Z"), ("me", "APPROVED", "2020-01-02T00:00:00Z", OLDER)])
    decided.call("finish", decided.run)
    assert decided.posted


def test_the_user_may_want_the_draft_after_an_approval_of_the_same_commit(decided):
    decided.reviews([("me", "APPROVED", "2020-01-01T00:00:00Z")])
    assert "ask them, and add --post if they want the draft" in decided.call("finish", decided.run)
    decided.call("finish", decided.run, "--post")
    assert decided.posted


def test_the_user_may_want_a_second_review_but_never_a_second_draft(decided):
    decided.reviews([("me", "COMMENTED", "2099-01-01T00:00:00Z")])
    decided.call("finish", decided.run, "--post")
    assert decided.posted
    (decided.root / "gh/posted.json").unlink()
    drafts = decided.drafts
    drafts["7"]["body"] += "\nMy own words."
    decided.write("gh/drafts.json", drafts)
    assert "Nothing new is posted: the user has an unsent draft" in decided.call("finish", decided.run, "--post", rc=1)
    assert decided.posted is None and decided.drafts == drafts and "Posted: PENDING review" in decided.ledger


@pytest.mark.parametrize("review", [("ann", "APPROVED", "2099-01-01T00:00:00Z"), ("me", "COMMENTED", "2020-01-01T00:00:00Z")])
def test_other_reviews_do_not(decided, review):
    decided.reviews([review])
    decided.call("finish", decided.run)
    assert decided.posted


def test_unread_comments_hold_the_draft_back(world):
    world.found([finding("A-1")])
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"))
    (world.root / "gh/refuse").touch()
    fast = world.root / "bin/sleep"  # between two tries of the comments
    fast.write_text("#!/bin/sh\n")
    fast.chmod(0o755)
    world.call("start", URL)
    world.decide(**{"A-1": blocking()})
    assert "GitHub did not give the PR's comments" in world.call("finish", world.run, rc=1)
    assert world.posted is None and world.ledger is None
    (world.root / "gh/refuse").unlink()
    world.answer("comments", assessments=[{"comment_id": "PC-1", "verdict": "VALID", "severity": "blocking", "overlaps_finding": "A-1",
                                           "reasoning": "true", "evidence": "app.txt:1"}], notes="")
    out = world.call("next", world.run)
    assert "comments_round opus: ok" in out and "opus: VALID blocking, the same as A-1" in out, "the decisions were written without them"
    world.call("finish", world.run)
    assert world.posted


def test_a_push_to_a_file_with_a_finding_is_looked_at_first(decided):
    decided.push("one\ntwo\n" + "".join(f"{n}\n" for n in range(3, 41)))
    out = decided.call("finish", decided.run, rc=1)
    assert "files with findings changed" in out and decided.posted is None and decided.ledger is None
    head = re.search(r'"head": "(\w+)"', out)[1]
    decided.decide(**{"A-1": blocking()}, head=head)
    decided.call("finish", decided.run)
    assert decided.posted["commit_id"] == decided.git("-C", str(decided.root / "origin"), "rev-parse", "HEAD~1")


def test_a_push_that_renames_the_file_is_looked_at_too(decided):
    decided.git("-C", str(decided.root / "origin"), "mv", "app.txt", "new.txt")
    decided.push("x\n", "other.txt")
    assert "files with findings changed" in decided.call("finish", decided.run, rc=1) and decided.posted is None


def test_a_push_elsewhere_does_not_matter(decided):
    reviewed = decided.git("-C", str(decided.root / "origin"), "rev-parse", "HEAD")
    decided.push("x\n", "other.txt")
    decided.call("finish", decided.run)
    assert decided.posted["commit_id"] == reviewed


def test_after_a_force_push_the_review_goes_on_a_commit_of_the_pr(decided):
    origin = str(decided.root / "origin")
    decided.git("-C", origin, "commit", "-q", "--amend", "-m", "other words")
    decided.push("x\n", "other.txt")
    decided.call("finish", decided.run)
    assert decided.posted["commit_id"] == decided.git("-C", origin, "rev-parse", "HEAD")


def test_after_a_force_push_that_changed_the_file_its_line_numbers_are_not_used(decided):
    decided.git("-C", str(decided.root / "origin"), "commit", "-q", "--amend", "-m", "other words")
    decided.push("zero\none\n" + "".join(f"{n}\n" for n in range(2, 41)))
    decided.call("finish", decided.run)
    assert decided.posted is None and "Posted: nothing: a force-push replaced the reviewed commit and changed app.txt" in decided.ledger


def test_the_review_it_names_after_a_rebase_starts(decided):
    """`start` alone takes a mere rebase for reviewed, though the base has moved the lines of a finding."""
    origin, lines = str(decided.root / "origin"), [str(n) for n in range(1, 41)]
    decided.git("-C", origin, "checkout", "-q", "main")
    decided.commit("\n".join([*lines[:20], "from the base", *lines[20:]]) + "\n")
    decided.git("-C", origin, "checkout", "-q", "feature")
    decided.git("-C", origin, "rebase", "-q", "main")
    head = decided.git("-C", origin, "rev-parse", "HEAD")
    decided.git("-C", origin, "update-ref", "refs/pull/7/head", head)
    decided.pull(headRefOid=head)
    decided.call("finish", decided.run)
    assert "ALREADY REVIEWED" in decided.call("start", URL, rc=3)
    named = re.search(r"`dual-review (start [^`]+)`", decided.ledger)[1]
    decided.call(*named.split())


# ── another session takes over ──
def test_an_unfinished_run_is_found_and_taken_over(decided):
    listed = decided.call("runs", "--open")
    assert listed == f"open  {URL}  {decided.run.name}\n"
    assert "Your step: run `dual-review finish" in decided.call("next", decided.run.name)
    assert "open step: finish" in decided.call("show", decided.run)
    out = decided.call("show", decided.run, "A-1")
    assert "claim A-1" in out and "You may write: blocking" in out
    decided.call("finish", decided.run)
    assert decided.call("runs", "--open") == ""
    assert decided.call("runs").startswith("closed  ")
    piped = subprocess.run(["bash", "-c", "dual-review runs | true"], env=decided.env, capture_output=True, text=True, check=True)
    assert piped.stderr == ""
    assert "Posted: PENDING" in decided.call("next", decided.run)


def test_a_checkout_that_was_tidied_away_is_made_again(world):
    world.found([finding("A-1")], [finding("B-1", line=2)])
    world.call("start", URL)
    checkout = world.checkout(world.run)
    shutil.rmtree(checkout)
    world.pairs()
    world.argue(2, "opus", verdict("B-1", "CONFIRM", "blocking"))
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"))
    assert "Your step: decide" in world.call("next", world.run)
    assert (checkout / "app.txt").read_text().startswith("one\n")


def test_a_review_outlives_the_worktree_it_was_started_in(world):
    work, aside = str(world.root / "work"), str(world.root / "aside")
    world.git("-C", work, "worktree", "add", "-q", "--detach", aside)
    world.found([finding("A-1")])
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"))
    world.call("start", URL, cwd="aside")
    world.git("-C", work, "worktree", "remove", "--force", aside)
    world.decide(**{"A-1": blocking()})
    world.push("x\n", "other.txt")
    world.call("finish", world.run)
    assert world.posted and not world.checkout(world.run).exists()


def test_a_finding_goes_on_a_file_whose_name_is_not_ascii(world):
    world.push("a\nb\n", 'caf\u00e9 "1".md')
    world.found([finding("A-1", file='caf\u00e9 "1".md', line=2)])
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"))
    world.call("start", URL)
    world.decide(**{"A-1": blocking()})
    world.call("finish", world.run)
    assert [(c["path"], c["line"]) for c in world.posted["comments"]] == [('caf\u00e9 "1".md', 2)]


def test_since_takes_the_name_of_a_run(decided):
    first = decided.run
    decided.call("start", URL, "--since", first.name)
    assert f"PRIOR_RUN={first}\n" in (decided.run / "config.env").read_text()
    assert "is not a dual-review run dir" in decided.call("start", URL, "--since", "nothing", rc=1)


def test_two_runs_of_a_pr_read_their_own_commit(decided):
    first = decided.run
    decided.push("zero\n" + "".join(f"{n}\n" for n in range(2, 41)))
    decided.call("start", URL)
    old, new = decided.checkout(first), decided.checkout(decided.run)
    assert (old / "app.txt").read_text().startswith("one\n") and (new / "app.txt").read_text().startswith("zero\n")
    decided.call("finish", first, "--no-post")
    assert not old.exists() and new.exists(), "finish takes only its own"


def leave(world, name, *args):
    """A worktree of a day ago beside the checkouts of the reviews, with a file that no commit has."""
    path = world.root / "wt/shop" / name
    world.git("-C", str(world.root / "work"), "worktree", "add", "-q", *(args or ["--detach"]), str(path))
    (path / "mine.txt").write_text("not committed")
    os.utime(path, (0, 0))
    return path


def test_what_unfinished_runs_left_a_day_ago_is_taken_away(decided):
    """Of every PR of the repository: most PRs are not reviewed a second time."""
    checkout, linked = decided.checkout(decided.run), Path(f"{decided.checkout(decided.run)}-linked")
    linked.mkdir()
    os.utime(checkout, (0, 0))
    others = [leave(decided, "pr-8-review"), leave(decided, "pr-81-20260101-000000-review")]
    decided.call("start", URL, "--force")
    assert not [path for path in (checkout, linked, *others) if path.exists()] and decided.checkout(decided.run).exists()


@pytest.mark.parametrize("name", ["pr-7-review-fixes", "pr-7-my-reviewed-idea", "pr-7-20260101-000000-review-2", "xpr-7-review"])
def test_a_worktree_of_the_user_stays(decided, name):
    path = leave(decided, name)
    decided.call("start", URL, "--force")
    assert (path / "mine.txt").exists()


def test_so_does_a_folder_a_locked_worktree_and_one_on_a_branch(decided):
    folder, branch = decided.root / "wt/shop/pr-7-notes-for-review", leave(decided, "pr-8-review", "-b", "mine")
    folder.mkdir()
    (folder / "mine.txt").write_text("a note")
    os.utime(folder, (0, 0))
    locked = leave(decided, "pr-7-20260101-000000-review")
    decided.git("-C", str(decided.root / "work"), "worktree", "lock", str(locked))
    decided.call("start", URL, "--force")
    assert [path for path in (folder, branch, locked) if not (path / "mine.txt").exists()] == []


def test_an_old_run_that_goes_on_keeps_its_checkout(world):
    world.found([finding("A-1")])
    world.call("start", URL, rc=1)  # nobody answers round 2 yet
    first, checkout = world.run, world.checkout(world.run)
    os.utime(checkout, (0, 0))
    world.argue(2, "sonnet", verdict("A-1", "CONFIRM", "blocking"))
    world.call("next", first)
    world.call("start", URL, "--force")
    assert (checkout / "app.txt").exists()


@pytest.mark.parametrize("age, newer", [("20200101-000000", False), (None, True)])
def test_an_old_or_replaced_run_is_not_open(decided, age, newer):
    if newer:
        shutil.copytree(decided.run, decided.root / "runs/shop-pr7-20990101-000000")
        assert decided.call("runs", "--open").count(URL) == 1
    else:
        decided.run.rename(decided.root / f"runs/shop-pr7-{age}")
        assert decided.call("runs", "--open") == ""


def test_the_pr_comes_before_the_flags(world):
    assert "comes first" in world.call("start", "--task", "x y", URL, rc=1)
    assert "comes first" in world.call("start", "--timeout", "900", URL, rc=1)
    assert "is not a run folder" in world.call("next", "nothing", rc=1)


def test_the_files_it_sends_the_judge_to_exist():
    skill = MODULE / "skills" / "dual-agent-pr-review"
    named = {name for file in ("scripts/review.py", "SKILL.md", "WORKFLOW.md") for name in re.findall(r"references/([\w-]+\.md)", (skill / file).read_text())}
    assert {"own-pr.md", "re-review.md", "failures.md"} <= named
    assert not [name for name in named if not (skill / "references" / name).exists()]
