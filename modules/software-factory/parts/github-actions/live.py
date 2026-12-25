"""The live check of the part `github-actions`: whether the step that the settings name succeeded in the workflow that
deploys a repo. The step asks the server which commit runs, so GitHub knows the answer already.

A merged pull request (PR) runs once the step succeeded for its commit or for a later one that has it: a run is often
cancelled when the next push comes. Until then the newest run since the merge decides, without those that did nothing.
Only runs count that deploy the commit they name: those that a push to the default branch started, or the clock, or
somebody by hand when the workflow takes no `inputs`.

What runs once is not asked about again. So a server that goes back to an older commit is not noticed, such as when
somebody runs an old run again.

`keep` saves calls: {"step": what it was read for, "prs": {address: its last answer, `live` or `none`},
"runs": {"<id>.<attempt>": how it ended}}"""
import json
import re
import subprocess
import sys
from datetime import UTC, datetime
from textwrap import dedent

WORKFLOWS = """query($owner:String!,$name:String!){repository(owner:$owner,name:$name){defaultBranchRef{name}
object(expression:"HEAD:.github/workflows"){... on Tree{entries{path object{... on Blob{text}}}}}}}"""
# How many runs and pushes a look asks about. It has 60 seconds, and one of them takes up to a second.
QUESTIONS = 30
UNREAD = "waiting", "its deploys are still being read, there are many: the next look goes on"
SETTLED = 600   # seconds after a merge until GitHub surely shows each run of its push
# What to do when GitHub gives no answer, by what it says; the first that fits.
ADVICE = (("resolve to a Repository", "sign in with an account that may see it: `gh auth switch`"),
          ("rate limit", "GitHub's limit is used up, it lets you read again within the hour"),
          ("auth login|Bad credentials", "run `gh auth login`"),
          ("", "it is read again in a few minutes; `gh auth status` says whether you are signed in"))

class Fail(Exception):
    """Something could not be read. The text is one line that says what to do."""

class Mistake(Fail):
    """One in a single repo, or in what the settings say about it: the others get their answers."""

def github(*args):
    try:
        ran = subprocess.run(["gh", "api", *args], capture_output=True, encoding="utf-8")
    except FileNotFoundError:
        raise Fail("`gh` is not installed: see https://cli.github.com, then run `gh auth login`") from None
    if ran.returncode:
        said = " ".join(ran.stderr.split())[:200]
        words, do = next(one for one in ADVICE if re.search(one[0], said))
        raise (Mistake if words == ADVICE[0][0] else Fail)(f'GitHub said "{said}": {do}')
    return json.loads(ran.stdout)

def runs_of(where, **wanted):
    """The newest 100 runs that fit, the newest first."""
    given = [arg for name, value in wanted.items() for arg in ("-f", f"{name}={value}")]
    return github(f"repos/{where}/runs", "--method", "GET", "-f", "per_page=100", *given)["workflow_runs"]

def iso(t):
    """As GitHub writes a time, so that the two compare."""
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

def below(key, text):
    """What stands below `key:` at the left edge of a YAML text, moved to that edge itself. None without such a key."""
    its = re.search(rf"""^(["']?){key}\1:(.*(?:\n(?: .*)?)*)""", text or "", re.M)
    return its and dedent(its[2])

def workflow(repo, step):
    """(the default branch, the path of the workflow with the step, whether some paths don't start it, the events of the
    runs that count)."""
    owner, name = repo.split("/")
    its = github("graphql", "-f", f"query={WORKFLOWS}", "-f", f"owner={owner}", "-f", f"name={name}",
                 )["data"]["repository"]
    # The `name` of a list entry, on its first line or a later one: that of a workflow or a job stands in no list.
    named = re.compile(rf"""^( *)- +(.*\n((\1  .*)?\n)*?\1  )?name: *(["']?){re.escape(step)}\5 *(#.*)?$""", re.M)
    files = {file["path"]: (file["object"].get("text") or "").replace("\r", "")
             for file in (its["object"] or {"entries": []})["entries"]}
    found = [path for path, text in files.items() if named.search(text)]
    if len(found) != 1:
        raise Mistake(f"{repo}: {len(found) or 'none'} of its workflows have a step `{step}`, and it takes one: mend "
                      "`step` under [part.github-actions] in your settings, or take `live` out of that repo's table")
    branch, (path,) = its["defaultBranchRef"]["name"], found
    text = re.sub(r"\s+#.*", "", files[path])
    push = below("push", below("on", text))
    if push is None or (re.search("^(branches|tags)", push, re.M)
                        and not re.search(rf"^branches:[^:]*\b{re.escape(branch)}\b", push, re.M)):
        raise Mistake(f"{repo}: only a deploy that a push to {branch} starts can be read, and {path} is none: it takes "
                      f"a line `push:` below `on:`, with {branch} by name if that says which branches. Mend the file, "
                      "or take `live` out of that repo's table in your settings")
    events = {"push", "schedule"}
    if not re.search(r"^ +inputs:", text, re.M):
        events.add("workflow_dispatch")
    return branch, path, bool(re.search("^paths(-ignore)?:", push, re.M)), events

def ended(repo, run, step):
    """How a run ended. `live`: the step succeeded in each job that has it, whatever went wrong after it. A job that
    never began has no steps, so nobody knows whether it has this one: then the whole run has to succeed."""
    if run["conclusion"] == "skipped":
        return "skipped"
    jobs = [job["steps"] for job in github(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]]
    if ({its["conclusion"] for job in jobs for its in job if its["name"] == step} == {"success"}
            and (run["conclusion"] == "success" or all(jobs))):
        return "live"
    if run["conclusion"] == "cancelled":
        return "stopped" if any(jobs) else "cancelled"
    return "unproven" if run["conclusion"] == "success" else "failed"

def carried(repo, commit, prs):
    """Which commits of these PRs `commit` has, itself too. Asks for the second of each, however long ago."""
    if not (others := {pr["sha"]: iso(pr["at"]) for pr in prs if pr["sha"] != commit}):
        return {commit}
    owner, name = repo.split("/")
    asks = " ".join(f'c{sha}:history(first:100,since:"{at}",until:"{at}"){{nodes{{oid}}}}'
                    for sha, at in others.items())
    got = github("graphql", "-f", f'query={{repository(owner:"{owner}",name:"{name}"){{object(oid:"{commit}")'
                 f"{{... on Commit{{{asks}}}}}}}}}")["data"]["repository"]["object"]
    return {commit, *(sha for sha in others if {"oid": sha} in got[f"c{sha}"]["nodes"])}

def look(repo, prs, now, step, known, ends, left):
    """{address: (state, say)} for these PRs of one repo. Adds to `ends` how its runs ended; what was kept of that is in
    `known`. `left` has an entry for each question that this look may still ask."""
    branch, path, leaves_out, events = workflow(repo, step)
    file = path.rpartition("/")[2]
    runs = [run for run in runs_of(f"{repo}/actions/workflows/{file}", branch=branch,
                                   created=f">={iso(min(pr['at'] for pr in prs))}") if run["event"] in events]
    later, has = [], set()
    for run in runs:
        key, end = f"{run['id']}.{run['run_attempt']}", None
        if run["status"] == "completed":
            if key not in known and not next(left, False):
                return {pr["pr"]: UNREAD for pr in prs}   # one that it has not read may have brought them
            end = ends[key] = known.get(key) or ended(repo, run, step)
        if end == "live":
            has, proof = carried(repo, run["head_sha"], prs), run["html_url"]
            break   # what an older one brought is in this one
        later.append((run, end))

    def left_out(pr):
        """Whether it was the path filter that kept its push from starting the deploy."""
        of_push = {run["path"] for run in runs_of(f"{repo}/actions", branch=branch, event="push", head_sha=pr["sha"])}
        # A push whose workflows GitHub could not start has a run too, with another path.
        return (of_push and path not in of_push and all(one.startswith(".github/workflows/") for one in of_push)
                and github(f"repos/{repo}/actions/workflows/{file}")["state"] == "active")

    def say(pr):
        if pr["sha"] in has:
            return "live", f"it runs: {proof}"
        if leaves_out and now - pr["at"] > SETTLED and pr["sha"] not in [run["head_sha"] for run in runs]:
            if not next(left, False):
                return UNREAD
            if left_out(pr):
                return "none", f"it deploys nothing: its push did not start {file}"
        since = [(run, end) for run, end in later if run["created_at"] >= iso(pr["at"])]
        if not since:
            return "waiting", "no deploy has started for it yet"
        run, end = next((one for one in since if one[1] not in ("cancelled", "skipped")), since[0])
        url = run["html_url"]
        unproven = "unknown", f"nobody looked whether it runs, the step did not run: {url}"
        return {None: ("waiting", f"its deploy is {run['status'].replace('_', ' ')}: {url}"),
                "cancelled": ("waiting", f"its deploy was cancelled, so it waits for the next one: {url}"),
                "skipped": unproven, "unproven": unproven,
                "stopped": ("failed", f"its last deploy was cancelled or ran out of time: {url}"),
                "failed": ("failed", f"its last deploy failed: {url}")}[end]
    return {pr["pr"]: say(pr) for pr in prs}

def check(merged, now, step, keep):
    if not isinstance(step, str) or not step:
        raise Fail('write `step = "<the name of the step that proves a deploy>"` under [part.github-actions] in your '
                   "settings")
    if keep.get("step") != step:
        keep = {"prs": {}, "runs": {}}
    said, ends, wrong, by_repo, left = {}, {}, [], {}, iter([True] * QUESTIONS)
    for pr in merged:
        by_repo.setdefault("/".join(pr["pr"].split("/")[3:5]), []).append(pr)
    for repo, prs in by_repo.items():
        said |= {pr["pr"]: keep["prs"][pr["pr"]] for pr in prs if pr["pr"] in keep["prs"]}
        if not (new := [pr for pr in prs if pr["pr"] not in said]):
            continue
        try:
            said |= look(repo, new, now, step, keep["runs"], ends, left)
        except Mistake as e:
            wrong.append(e)
            said |= {pr["pr"]: ("unknown", f"{e}") for pr in new}
    if wrong and len(wrong) == len(by_repo):
        raise wrong[0]
    return {"live": [{"pr": pr, "state": state, "say": say} for pr, (state, say) in said.items()],
            "keep": {"step": step, "prs": {pr: one for pr, one in said.items() if one[0] in ("live", "none")},
                     "runs": ends}}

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
