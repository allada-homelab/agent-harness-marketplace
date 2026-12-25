#!/usr/bin/env python3
"""A `gh` stand-in for pr-flow tests. Replays canned responses from FAKE_GH_REPLAY."""
import json
import os
import shutil
import signal
import subprocess
import sys
import time

argv = sys.argv[1:]
if argv[:2] == ["event", "listen"]:
    # FAKE_GH_EVENTS: what `gh event listen` does, in order: a string to print, {"reads": n} to wait until the PR was read
    # n times, {"view": v} to make v the PR's view from now on, or an exit code. After the last step it stays until it is
    # killed. Without the variable this is a gh that cannot listen.
    script = os.environ.get("FAKE_GH_EVENTS")
    for step in json.load(open(script)) if script else [1]:
        if isinstance(step, int):
            sys.exit(step)
        if isinstance(step, str):
            print(step, flush=True)
        elif "reads" in step:
            while open(os.environ["FAKE_GH_LOG"]).read().count('["pr", "view"') < step["reads"]:
                time.sleep(0.02)
        else:
            with open(script + ".new", "w") as f:
                json.dump(step["view"], f)
            os.replace(script + ".new", script + ".view")
    with open(script + ".new", "w") as f:   # a test reads the file as soon as it is there
        json.dump([os.getpid(), argv, os.getcwd()], f)
    os.replace(script + ".new", script + ".pid")
    signal.pause()
replay_path = os.environ.get("FAKE_GH_REPLAY")
replay = json.load(open(replay_path)) if replay_path and os.path.exists(replay_path) else {}
now_view = os.environ.get("FAKE_GH_EVENTS", "") + ".view"
if os.path.exists(now_view):
    replay["pr_view"] = [json.load(open(now_view))]
log = os.environ.get("FAKE_GH_LOG")
if log:
    with open(log, "a") as f:
        f.write(json.dumps(argv) + "\n")


def save():
    if replay_path:
        json.dump(replay, open(replay_path, "w"))


if argv[:2] == ["pr", "view"]:
    views = replay.get("pr_view") or []
    if "--json" in argv and "url,state,headRefOid" in argv:
        url = replay.get("pr_url") or ""
        # pr_head_label: the head label the PR answers to (owner:branch for a fork's PR).
        if not url or replay.get("pr_head_label", argv[2]) != argv[2]:
            sys.exit(1)
        # pr_head: the PR's head commit; by default the commit checked out here.
        head = replay.get("pr_head") or subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                                                       text=True).stdout.strip()
        print(json.dumps({"url": url, "state": replay.get("pr_state", "OPEN"), "headRefOid": head}))
        sys.exit(0)
    if "--json" in argv and "headRefName,baseRefName,state,isCrossRepository" in argv:
        # pr_info: what `start --pr` reads about the PR it adopts.
        print(json.dumps(replay["pr_info"]))
        sys.exit(0)
    if argv[3:] == ["--json", "body"]:
        print(json.dumps({"body": replay.get("live_body", "")}))
        sys.exit(0)
    if argv[3:5] == ["--json", "mergeCommit"]:
        # merge_commit: what the merge became. By default a commit that git does not have, so it is on every branch (compare).
        print(replay.get("merge_commit", "c" * 40))
        sys.exit(0)
    if "by_url" in replay:
        # by_url: {PR url or number: its view}, for commands that read several PRs; "" is the branch's own.
        print(json.dumps(replay["by_url"][argv[2] if argv[2] != "--json" else ""]))
        sys.exit(0)
    if not views:
        sys.exit(1)
    cur = views[0] if len(views) == 1 else views.pop(0)
    save()
    if isinstance(cur, dict) and cur.get("__rmtree__"):
        # __rmtree__: a directory that disappears during this read (a worktree torn down mid-watch).
        shutil.rmtree(cur.pop("__rmtree__"))
    if isinstance(cur, dict) and cur.get("__fail__"):
        # __fail__: True for a generic failure, or the stderr text gh would print.
        print("boom" if cur["__fail__"] is True else cur["__fail__"], file=sys.stderr)
        sys.exit(1)
    print(json.dumps(cur))
elif argv[:2] == ["pr", "create"]:
    # create_errors: what each call prints on stderr before one works. create_made: the PR exists after the first all the same.
    if errors := replay.get("create_errors"):
        print(errors.pop(0), file=sys.stderr)
        if replay.get("create_made"):
            replay["pr_url"] = "https://github.com/o/r/pull/8"
        save()
        sys.exit(1)
    print("https://github.com/o/r/pull/7")
elif argv[:2] == ["repo", "view"]:
    if any("isFork" in a for a in argv):
        print(replay.get("fork_owner", ""))
    elif "visibility" in argv:
        if replay.get("visibility_fail"):
            print("boom", file=sys.stderr)
            sys.exit(1)
        print(replay.get("visibility", "PUBLIC"))
    elif "defaultBranchRef" in argv:
        # default_branch_fails: how many reads fail before one works.
        if replay.get("default_branch_fails"):
            replay["default_branch_fails"] -= 1
            save()
            sys.exit("boom")
        print(replay.get("default_branch", "main"))
    else:
        print("o r")
elif argv[0] == "api" and any("/compare/" in a for a in argv):
    # <branch>...<commit>, worked out in the test's origin as GitHub does. compare_fails: {what is asked: how many reads of it fail before one works}.
    asked = argv[argv.index("--jq") + 1]
    if replay.get("compare_fails", {}).get(asked):
        replay["compare_fails"][asked] -= 1
        save()
        sys.exit("boom")
    branch, commit = next(a for a in argv if "/compare/" in a).split("/compare/")[1].split("?")[0].split("...")
    origin = subprocess.run(["git", "config", "remote.origin.url"], capture_output=True, text=True).stdout.strip()

    def in_origin(*args):
        return subprocess.run(["git", "-C", origin, *args], capture_output=True, text=True)
    known, branch = in_origin("cat-file", "-e", f"{commit}^{{commit}}").returncode == 0, f"refs/heads/{branch}"
    reached = not known or in_origin("merge-base", "--is-ancestor", commit, branch).returncode == 0
    print({".status": "behind" if reached else "diverged",
           ".merge_base_commit.sha": in_origin("merge-base", branch, commit).stdout.strip(),
           ".commits[].sha": in_origin("rev-list", f"{branch}..{commit}").stdout.strip()}[asked])
elif argv[0] == "api" and "/pulls/" in argv[1]:
    # rebaseable: whether GitHub can rebase the PR, one answer per read; the last repeats. None: not known yet.
    answers = replay.get("rebaseable", [True])
    print({True: "true", False: "false", None: ""}[answers[0] if len(answers) == 1 else answers.pop(0)])
    save()
elif argv[0] == "api" and "/branches/" in argv[1]:
    # required_checks / ruleset_checks: check names branch protection / a ruleset requires (post --jq).
    if replay.get("required_fail"):
        print("boom", file=sys.stderr)
        sys.exit(1)
    if replay.get("rules_plan_403") and "/rules/" in argv[1]:
        print("gh: Upgrade to GitHub Pro or make this repository public to enable this feature. (HTTP 403)",
              file=sys.stderr)
        sys.exit(1)
    print("\n".join(replay.get("ruleset_checks" if "/rules/" in argv[1] else "required_checks", [])))
elif argv[0] == "api" and argv[1].split("/")[-1].isdigit() and "/actions/runs/" in argv[1]:
    # A run's attempt goes up with each rerun; run_busy: how many reads after a rerun still find it running.
    attempt, busy = 1 + replay.get("reran", {}).get(argv[1].split("/")[-1], 0), replay.get("run_busy", 0)
    if attempt > 1 and busy:
        replay["run_busy"] = busy - 1
        save()
    print(attempt, "in_progress" if attempt > 1 and busy else "completed", sep="\t")
elif argv[0] == "api" and "/actions/runs" in argv[1]:
    if replay.get("runs_fail"):
        print("boom", file=sys.stderr)
        sys.exit(1)
    if ".total_count" in argv:
        # workflow_runs: Actions runs GitHub has for the head. Default 1 = "CI exists and is
        # registering", which keeps the pre-existing grace-window semantics for older tests.
        print(int(replay.get("workflow_runs", 1)))
    else:
        # runs: the head's runs as [{"id": …, "name": <workflow name>, "status": …}], or a list of
        # such answers, one per read; the last repeats. None is a failed read.
        runs = replay.get("runs", [])
        if runs and not isinstance(runs[0], dict):
            runs = runs.pop(0) if len(runs) > 1 else runs[0]
            save()
        if runs is None:
            print("boom", file=sys.stderr)
            sys.exit(1)
        print(json.dumps(runs))
elif argv[:2] == ["pr", "edit"]:
    pass
elif argv[:3] == ["event", "subscription", "list"]:
    # subscriptions: the account's own, as {id: [the PR's url, *its event types]}. slow_list: a file to make at the start of a slow list.
    if "slow_list" in replay:
        open(replay["slow_list"], "w").close()
        time.sleep(3)
    print(json.dumps([{"id": i, "resourceUrl": url, "eventTypes": types} for i, (url, *types) in replay.get("subscriptions", {}).items()]))
elif argv[:3] == ["event", "subscription", "delete"]:
    del replay["subscriptions"][argv[3]]
    save()
elif argv[:2] == ["api", "graphql"] and any("mergeCommitAllowed" in a for a in argv):
    # merge_methods: what the repo allows; protection, base_rules: what the base's protection and its rulesets say.
    # merge_methods_fail: how many reads fail before one works.
    if replay.get("merge_methods_fail"):
        replay["merge_methods_fail"] -= 1
        save()
        sys.exit("boom")
    allowed = replay.get("merge_methods", ["merge", "squash", "rebase"])
    print(json.dumps({"data": {"repository": {
        "mergeCommitAllowed": "merge" in allowed, "squashMergeAllowed": "squash" in allowed, "rebaseMergeAllowed": "rebase" in allowed,
        "ref": {"refUpdateRule": replay.get("protection"), "rules": {"nodes": replay.get("base_rules", [])}}}}}))
elif argv[:2] == ["api", "graphql"] and any("latestOpinionatedReviews" in a for a in argv):
    # approvals: successive answers, each a list of [state, author type, commit ("h1" when left out)]; the last repeats.
    answers = replay.get("approvals") or [[]]
    cur = answers[0] if len(answers) == 1 else answers.pop(0)
    save()
    print(json.dumps({"data": {"repository": {"pullRequest": {"latestOpinionatedReviews": {"nodes": [
        {"state": state, "author": {"__typename": kind}, "commit": {"oid": (commit or ["h1"])[0]}}
        for state, kind, *commit in cur]}}}}}))
elif argv[:2] == ["api", "graphql"] and any("BASE_REF_CHANGED_EVENT" in a for a in argv):
    # targeted: {a branch the PR targets or targeted before: the commits the branch's own PR ended in, the last one first}.
    print(json.dumps({"data": {"repository": {"pullRequest": {"timelineItems": {"nodes": [
        {"was": branch} for branch in replay.get("targeted", {}) if branch != replay["pr_view"][0]["baseRefName"]]}}}}}))
elif argv[:2] == ["api", "graphql"] and any("HEAD_REF_FORCE_PUSHED_EVENT" in a for a in argv) and "prs_of" in replay:
    # prs_of: {a branch: its PRs, the newest last, as GitHub shows them}, or None when GitHub cannot be read.
    if replay["prs_of"] is None:
        sys.exit("HTTP 502")
    prs = replay["prs_of"].get(next(a[2:] for a in argv if a.startswith("b=")), [])
    print(json.dumps({"data": {"repository": {"pullRequests": {"nodes": prs}}}}))
elif argv[:2] == ["api", "graphql"] and any("HEAD_REF_FORCE_PUSHED_EVENT" in a for a in argv):
    ends = replay.get("targeted", {}).get(next(a[2:] for a in argv if a.startswith("b=")))
    print(json.dumps({"data": {"repository": {"pullRequests": {"nodes": [
        {"isCrossRepository": False, "headRefOid": ends[0],
         "timelineItems": {"nodes": [{"beforeCommit": {"oid": sha}} for sha in ends[1:]]}}] if ends else []}}}}))
elif argv[:2] == ["api", "graphql"] and any("mutation" in a for a in argv):
    print(json.dumps({"data": {"addPullRequestReviewThreadReply": {"comment": {"url": "https://github.com/o/r/pull/7#r1"}}}}))
elif argv[:2] == ["api", "graphql"] and any("isInMergeQueue" in a for a in argv):
    # merge_queue: successive answers (state, isInMergeQueue, mergeQueueEntry, autoMergeRequest); the last repeats.
    answers = replay.get("merge_queue") or [{"state": "OPEN"}]
    cur = answers[0] if len(answers) == 1 else answers.pop(0)
    save()
    if cur.get("__fail__"):
        print("boom", file=sys.stderr)
        sys.exit(1)
    print(json.dumps({"data": {"repository": {"pullRequest": cur}}}))
elif argv[:2] == ["api", "graphql"] and any("history(first:" in a for a in argv):
    # base_checks: the check nodes of the base's last commits, newest commit first.
    print(json.dumps({"data": {"repository": {"ref": {"target": {"history": {"nodes": [
        {"statusCheckRollup": {"contexts": {"nodes": nodes}}} for nodes in replay.get("base_checks", [])]}}}}}}))
elif argv[0] == "api" and "/actions/jobs/" in argv[1]:
    # job_logs: {job id: its log}. gh_old: a gh without the flag; a newer one refuses colour without it.
    if replay.get("gh_old") and "--allow-escape-sequences" in argv:
        sys.exit("unknown flag: --allow-escape-sequences")
    if not replay.get("gh_old") and "--allow-escape-sequences" not in argv:
        sys.exit("the response contains terminal escape sequences; pass --allow-escape-sequences to output it anyway")
    print(replay.get("job_logs", {}).get(argv[1].split("/")[-2], ""))
elif argv[:2] == ["run", "rerun"]:
    if argv[2] in replay.get("rerun_refused", []):
        print("run cannot be rerun", file=sys.stderr)
        sys.exit(1)
    replay.setdefault("reran", {})[argv[2]] = 1
    save()
elif argv[:2] == ["api", "graphql"]:
    gql_resps = replay.get("graphql_responses")
    if gql_resps:
        cur = gql_resps[0] if len(gql_resps) == 1 else gql_resps.pop(0)
        save()
        print(json.dumps(cur))
    else:
        n = int(replay.get("threads_unresolved", 0))
        k = int(replay.get("threads_outdated", 0))
        nodes = ([{"isResolved": False, "isOutdated": False}] * (n - k)
                 + [{"isResolved": False, "isOutdated": True}] * k
                 + [{"isResolved": True, "isOutdated": False}])
        print(json.dumps({"data": {"repository": {"pullRequest": {
            "reviewThreads": {"pageInfo": {"hasNextPage": False, "endCursor": None}, "nodes": nodes}}}}}))
elif argv[:2] == ["run", "view"]:
    print("\n".join(f"LOG-FOR-{argv[2]} line {i}" for i in range(300)))
elif argv[:2] == ["pr", "merge"]:
    # cwd_pr_merged: the cwd's repo has its own, already-merged PR with this number. Real gh
    # resolves a bare number there, warns "already merged" and exits 0 without merging anything.
    if replay.get("cwd_pr_merged") and not argv[2].startswith("https://"):
        print(f"! Pull request other/repo#{argv[2]} was already merged", file=sys.stderr)
        sys.exit(0)
    if replay.get("merge_races"):
        replay["merge_races"] -= 1
        save()
        print("GraphQL: Base branch was modified. Review and try the merge again. (mergePullRequest)", file=sys.stderr)
        sys.exit(1)
    if replay.get("merge_fails"):
        print("boom", file=sys.stderr)
        sys.exit(1)
    views = replay.get("pr_view") or []
    if "--match-head-commit" in argv:
        wanted = argv[argv.index("--match-head-commit") + 1]
        current = views[0].get("headRefOid") if views else None
        if wanted != current:
            print("head has been modified since --match-head-commit was set", file=sys.stderr)
            sys.exit(1)
    if views:
        merged = dict(views[-1], state="MERGED")
        # merge_lag / merge_lag_fail: post-merge `pr view` reads that still say OPEN or fail transiently.
        lag_fails = [{"__fail__": True}] * int(replay.get("merge_lag_fail", 0))
        lag_opens = [dict(views[-1], state="OPEN")] * int(replay.get("merge_lag", 0))
        replay["pr_view"] = lag_fails + lag_opens + [merged]
        save()
        if os.path.exists(now_view):
            os.remove(now_view)
elif argv[:2] == ["pr", "ready"]:
    replay["pr_view"] = [dict(v, isDraft=False) for v in replay.get("pr_view") or []]
    save()
elif argv[:2] == ["api", "user"]:
    print("me")
elif argv[:2] == ["pr", "list"] and "merged" in argv:
    # merged_heads: the head commits of the PRs merged into the base.
    print(json.dumps([{"headRefOid": sha} for sha in replay.get("merged_heads", [])]))
elif argv[:2] == ["pr", "list"] and "author,isCrossRepository" in argv:
    # pr_authors: who opened the PRs that have the branch as their head.
    print(json.dumps([{"author": {"login": who}, "isCrossRepository": False} for who in replay.get("pr_authors", [])]))
elif argv[:2] == ["pr", "list"] and ("-R" in argv or not {"--author", "--base", "--head"} & set(argv)):
    # open_prs: every open PR of the repo, or a list of such answers, one per read; the last repeats.
    rows = replay.get("open_prs", [])
    if rows and isinstance(rows[0], list):
        rows = rows.pop(0) if len(rows) > 1 else rows[0]
        save()
    print(json.dumps(rows))
elif argv[:2] == ["pr", "list"] and "--author" in argv:
    print("\n".join(replay.get("my_prs", [])))
elif argv[:2] == ["pr", "list"] and "--base" in argv:
    print("\n".join(replay.get("stacked", {}).get(argv[argv.index("--base") + 1], [])))
elif argv[:2] == ["pr", "list"]:
    head = argv[argv.index("--head") + 1]
    if "prs_by_head" in replay:
        print(json.dumps(replay["prs_by_head"].get(head, [])))
    elif head in replay.get("merged_branches", []):
        p = subprocess.run(["git", "rev-parse", f"refs/heads/{head}"], capture_output=True, text=True)
        sha = p.stdout.strip() if p.returncode == 0 else ""
        print(json.dumps([{"state": "MERGED", "headRefOid": sha}]))
    else:
        print("[]")
else:
    print(f"fake_gh: unhandled {argv}", file=sys.stderr)
    sys.exit(1)
