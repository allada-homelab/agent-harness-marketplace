"""The live check of the part `github-actions`: whether the step that the settings name succeeded in the workflow that
deploys a repo. The step asks the server which commit runs, so GitHub knows the answer already.

A merged pull request (PR) runs once a whole run with that step succeeded for its commit or for a later one that has
it: a run is often cancelled when the next push comes. Until then the newest run since the merge decides, without those
that did nothing. Only runs count that deploy the commit they name: those that a push to the default branch started, or
the clock, or somebody by hand when the workflow takes no `inputs`.

What runs once is not asked about again. So a server that goes back to an older commit is not noticed, such as when
somebody runs an old run again.

`keep` is what was read for this `step`: {"step", "prs": {address: what was said of one that runs}, "repos":
{"octocat/hello": {"at": when it was last read, "runs": {"<id>.<attempt>": how it ended}, "said": {address: what was
said of it last}, "wrong": what is, or ""}}}"""
import json
import re
import subprocess
import sys
import time
from datetime import UTC, datetime
from textwrap import dedent

BEGAN = time.monotonic()
WORKFLOWS = """query($owner:String!,$name:String!){repository(owner:$owner,name:$name){defaultBranchRef{name}
object(expression:"HEAD:.github/workflows"){... on Tree{entries{path object{... on Blob{text}}}}}}}"""
# What is said of a PR by how the run that decides ended. Any other is not over yet.
UNPROVEN = "unknown", "its deploy ended without a success of the step, so nobody knows whether it runs"
SAYS = {"failed": ("failed", "its last deploy failed"),
        "stopped": ("failed", "its last deploy was cancelled or ran out of time"),
        "cancelled": ("waiting", "its deploy was cancelled, so it waits for the next one"),
        "skipped": UNPROVEN, "unproven": UNPROVEN}
UNREAD = "waiting", "its deploys are still being read, there are many: the next look goes on"
# What to do when GitHub gives no answer, by what it says; the first that fits.
ADVICE = (("rate limit", "GitHub's limit is used up, it lets you read again within the hour"),
          ("auth login|Bad credentials", "run `gh auth login`"),
          ("", "it is read again in a few minutes; `gh auth status` says whether you are signed in"))

class Fail(Exception):
    """Nothing can be read. The text is one line that says what to do."""

class Mistake(Exception):
    """One repo can't be read, the others can. The text goes on after its name."""

def late():
    """The factory stops a look after 60 seconds, and then keeps nothing of it."""
    return time.monotonic() - BEGAN > 40

def github(*args):
    try:
        ran = subprocess.run(["gh", "api", *args], capture_output=True, encoding="utf-8")
    except FileNotFoundError:
        raise Fail("`gh` is not installed: see https://cli.github.com, then run `gh auth login`") from None
    if ran.returncode:
        said = " ".join(ran.stderr.split())
        # What it refuses for one repo, but not for all: those of ADVICE, or when it is down. GraphQL refuses without a
        # code, and says so in its answer.
        refused = "HTTP 4" in said or re.search('"type": *"(FORBIDDEN|NOT_FOUND)"', ran.stdout)
        if refused and not re.search("HTTP 401|HTTP 429|rate limit", said):
            raise Mistake(f'GitHub said "{said[:200]}": sign in with an account that may read it, `gh auth login`')
        raise Fail(f'GitHub said "{said[:200]}": {next(do for words, do in ADVICE if re.search(words, said))}')
    return json.loads(ran.stdout)

def iso(t):
    """As GitHub writes a time, so that the two compare."""
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

def below(key, text):
    """The lines below `key:` at the left edge of a YAML text, moved to that edge. None when more stands on its line."""
    its = re.search(rf"""^(["']?){key}\1: *((\n( .*)?)+)""", text or "", re.M)
    return its and dedent(its[2])

def workflow(repo, step):
    """(the default branch, the file of the workflow with the step, the events of the runs that count)."""
    owner, name = repo.split("/")
    its = github("graphql", "-f", f"query={WORKFLOWS}", "-f", f"owner={owner}", "-f", f"name={name}",
                 )["data"]["repository"]
    # The `name` of a list entry, on its first line or a later one: that of a workflow or a job stands in no list.
    named = re.compile(rf"""^( *)- +(.*\n((\1  .*)?\n)*?\1  )?name: *(["']?){re.escape(step)}\5 *(#.*)?$""", re.M)
    files = {file["path"]: (file["object"].get("text") or "").replace("\r", "")
             for file in (its["object"] or {"entries": []})["entries"]}
    found = [path for path, text in files.items() if named.search(text)]
    if len(found) != 1:
        raise Mistake(f"{len(found) or 'none'} of its workflows have a step `{step}`, and it takes one: mend `step` "
                      "under [part.github-actions] in your settings, or take `live` out of that repo's table")
    branch, (path,) = its["defaultBranchRef"]["name"], found
    text = re.sub(r"\s+#.*", "", files[path])
    push = below("push", below("on", text))
    # Any line but `paths` may keep the default branch out, unless it is an entry of `branches` itself.
    entry = rf"""^(["']?)branches\1:(.*\n(?=[ -]))*.*([\[,]|- ) *(["']?){re.escape(branch)}\4 *([],]|$)"""
    if push is None or (re.search(r"""^(?!["']?paths(-ignore)?["']?:|[ -]|$)""", push, re.M)
                        and not re.search(entry, push, re.M)):
        raise Mistake(f"nobody can be sure that a push to {branch} starts {path}: it takes a line with only `push:` "
                      f"below `on:`, and {branch} itself among its `branches` if there are any. Mend that file, or "
                      "take `live` out of that repo's table in your settings")
    by_hand = set() if re.search(r"""\binputs["']? *:""", text) else {"workflow_dispatch"}
    return branch, path.rpartition("/")[2], {"push", "schedule"} | by_hand

def ended(repo, run, step):
    """How a run ended: `live`, or a word of SAYS. A job that never began has no steps."""
    if run["conclusion"] not in ("success", "cancelled"):
        return "skipped" if run["conclusion"] == "skipped" else "failed"
    jobs = [job["steps"] for job in github(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]]
    if run["conclusion"] == "cancelled":
        return "stopped" if any(jobs) else "cancelled"
    proofs = {its["conclusion"] for job in jobs for its in job if its["name"] == step}
    return "live" if proofs == {"success"} else "unproven"

def carried(repo, commit, prs):
    """Which commits of these PRs `commit` has. Asks for the second of each, however long ago."""
    owner, name = repo.split("/")
    asks = " ".join(f'c{pr["sha"]}:history(first:100,since:"{iso(pr["at"])}",until:"{iso(pr["at"])}"){{nodes{{oid}}}}'
                    for pr in prs)
    got = github("graphql", "-f", f'query={{repository(owner:"{owner}",name:"{name}"){{object(oid:"{commit}")'
                 f"{{... on Commit{{{asks}}}}}}}}}")["data"]["repository"]["object"]
    return {pr["sha"] for pr in prs if {"oid": pr["sha"]} in got[f"c{pr['sha']}"]["nodes"]}

def look(repo, prs, step, kept):
    """{address: (state, say)} for these PRs of one repo, or {} when the time is over before all that counts is read.
    `kept` is what `keep` has of the repo: adds how its runs ended."""
    branch, file, events = workflow(repo, step)
    newest = github(f"repos/{repo}/actions/workflows/{file}/runs", "--method", "GET", "-f", "per_page=100",
                    "-f", f"branch={branch}", "-f", f"created=>={iso(min(pr['at'] for pr in prs))}")["workflow_runs"]
    runs = {f"{run['id']}.{run['run_attempt']}": run for run in newest if run["event"] in events}
    ends = kept["runs"] = {key: end for key, end in kept["runs"].items() if key in runs}
    later, has, proof = [], set(), ""
    for key, run in runs.items():
        if run["status"] == "completed" and key not in ends:
            if late():
                return {}   # what it has not read may have brought them
            ends[key] = ended(repo, run, step)
        if ends.get(key) == "live":
            has, proof = carried(repo, run["head_sha"], prs), run["html_url"]
            break   # what an older one brought is in this one
        later.append((run, ends.get(key, run["status"])))

    def say(pr):
        if pr["sha"] in has:
            return "live", f"it runs: {proof}"
        since = [(run, end) for run, end in later if run["created_at"] >= iso(pr["at"])]
        if not since:
            return "waiting", "no deploy has started for it yet; if its files start none, the next one brings it"
        run, end = next((one for one in since if one[1] not in ("cancelled", "skipped")), since[0])
        state, words = SAYS.get(end) or ("waiting", f"its deploy is {end.replace('_', ' ')}")
        return state, f"{words}: {run['html_url']}"
    return {pr["pr"]: say(pr) for pr in prs}

def check(merged, now, step, keep):
    if not isinstance(step, str) or not step:
        raise Fail('write `step = "<the name of the step that proves a deploy>"` under [part.github-actions] in your '
                   "settings")
    if keep.get("step") != step:
        keep = {"prs": {}, "repos": {}}
    said, by_repo = {}, {}
    for pr in merged:
        if pr["pr"] in keep["prs"]:
            said[pr["pr"]] = "live", keep["prs"][pr["pr"]]
        else:
            by_repo.setdefault("/".join(pr["pr"].split("/")[3:5]), []).append(pr)
    repos = {repo: keep["repos"].get(repo, {"at": 0, "runs": {}, "said": {}, "wrong": ""}) for repo in by_repo}
    for repo in sorted(repos, key=lambda one: repos[one]["at"]):   # so each has its turn, however little fits in
        its, kept = {}, repos[repo]
        if not late():
            kept |= {"at": now, "wrong": ""}
            try:
                its = look(repo, by_repo[repo], step, kept)
            except Mistake as e:
                kept["wrong"] = f"{e}"
        if not kept["wrong"]:
            kept["said"] = {pr["pr"]: its.get(pr["pr"]) or kept["said"].get(pr["pr"], UNREAD) for pr in by_repo[repo]}
            said |= kept["said"]
    wrong = "; ".join(f"{repo}: {kept['wrong']}" for repo, kept in repos.items() if kept["wrong"])
    return {"live": [{"pr": pr, "state": state, "say": say} for pr, (state, say) in said.items()],
            "keep": {"step": step, "prs": {pr: say for pr, (state, say) in said.items() if state == "live"},
                     "repos": repos}, **({"error": wrong} if wrong else {})}

def main(ask):
    try:
        return check(ask["merged"], ask["now"], ask["settings"].get("step"), ask["keep"])
    except Fail as e:
        return {"error": f"{e}"}
    except (LookupError, TypeError, ValueError, AttributeError) as e:
        return {"error": f"GitHub's answer has a form that this version can't read ({e!r:.150}): update the plugin, "
                         "or report it"}

if __name__ == "__main__":
    print(json.dumps(main(json.load(sys.stdin))))
