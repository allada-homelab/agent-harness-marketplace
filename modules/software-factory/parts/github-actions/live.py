"""The live check of the part `github-actions`: whether the step that the settings name succeeded in the workflow that
deploys a repo. The step asks the server which commit runs, so GitHub knows the answer already.

A merged pull request (PR) runs once the step succeeded for its commit or for a later one that has it: a run is often
cancelled when the next push comes. Until then the newest run since the merge decides, without the cancelled ones.

What runs once is not asked about again. So a server that goes back to an older commit is not noticed, such as when
somebody runs an old run again.

`keep` saves calls: {"prs": {address: its last answer, `live` or `none`}, "runs": {"<id>.<attempt>": how it ended}}"""
import json
import re
import subprocess
import sys
from datetime import UTC, datetime

WORKFLOWS = """query($owner:String!,$name:String!){repository(owner:$owner,name:$name){defaultBranchRef{name}
object(expression:"HEAD:.github/workflows"){... on Tree{entries{path object{... on Blob{text}}}}}}}"""
PATHS = re.compile(r"^ +paths(-ignore)?:", re.M)
# How a run ended in which the step did not succeed. Any other end is a failure.
ENDS = {"success": "unproven", "skipped": "unproven", "cancelled": "cancelled"}
# What to do when GitHub gives no answer, by what it says; the first that fits.
ADVICE = (("resolve to a Repository", "sign in with an account that may see it: `gh auth switch`"),
          ("rate limit", "GitHub's limit is used up, it lets you read again within the hour"),
          ("auth login|Bad credentials", "run `gh auth login`"),
          ("", "it is read again in a few minutes; `gh auth status` says whether you are signed in"))


class Fail(Exception):
    """Something could not be read. The text is one line that says what to do."""


def github(*args):
    try:
        ran = subprocess.run(["gh", "api", *args], capture_output=True, encoding="utf-8")
    except FileNotFoundError:
        raise Fail("`gh` is not installed: see https://cli.github.com, then run `gh auth login`") from None
    if ran.returncode:
        said = " ".join(ran.stderr.split())[:200]
        raise Fail(f'GitHub said "{said}": {next(do for words, do in ADVICE if re.search(words, said))}')
    return json.loads(ran.stdout)


def runs_of(where, **wanted):
    """The newest 100 runs that fit, the newest first, without those of PRs: a fork may call its branch `main` too."""
    given = [arg for name, value in wanted.items() for arg in ("-f", f"{name}={value}")]
    got = github(f"repos/{where}/runs", "--method", "GET", "-f", "per_page=100", *given)["workflow_runs"]
    return [run for run in got if not run["event"].startswith("pull_request")]


def iso(t):
    """As GitHub writes a time, so that the two compare."""
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def workflow(repo, step):
    """(the default branch, the path of the workflow with the step, whether some paths don't start it)."""
    owner, name = repo.split("/")
    its = github("graphql", "-f", f"query={WORKFLOWS}", "-f", f"owner={owner}", "-f", f"name={name}",
                 )["data"]["repository"]
    named = re.compile(rf"""^[ -]*name: *(["']?){re.escape(step)}\1 *(#.*)?$""", re.M)
    files = (its["object"] or {"entries": []})["entries"]
    found = [(file["path"], text) for file in files if named.search(text := file["object"].get("text") or "")]
    if len(found) != 1:
        raise Fail(f"{repo}: {len(found) or 'none'} of its workflows have a step `{step}`, and it takes one: mend "
                   "`step` under [part.github-actions] in your settings, or take `live` out of that repo's table")
    (path, text), = found
    return its["defaultBranchRef"]["name"], path, bool(PATHS.search(text))


def ended(repo, run, step):
    """How a run ended: `live` when the step succeeded in each job that has it, whatever else went wrong. A job that
    never began has no steps."""
    jobs = github(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
    steps = {its["conclusion"] for job in jobs for its in job["steps"] if its["name"] == step}
    return "live" if steps == {"success"} else ENDS.get(run["conclusion"], "failed")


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


def look(repo, prs, step, known):
    """({address: (state, say)} for these PRs of one repo, {run: how it ended})."""
    branch, path, leaves_out = workflow(repo, step)
    file = path.rpartition("/")[2]
    runs = runs_of(f"{repo}/actions/workflows/{file}", branch=branch, created=f">={iso(min(pr['at'] for pr in prs))}")
    ends, later, has = {}, [], set()
    for run in runs:
        key = f"{run['id']}.{run['run_attempt']}"
        if run["status"] == "completed":
            ends[key] = known.get(key) or ended(repo, run, step)
        if ends.get(key) == "live":
            has, proof = carried(repo, run["head_sha"], prs), run["html_url"]
            break   # what an older one brought is in this one
        later.append((run, ends.get(key)))

    def say(pr):
        if pr["sha"] in has:
            return "live", f"it runs: {proof}"
        if leaves_out and pr["sha"] not in [run["head_sha"] for run in runs]:
            of_push = runs_of(f"{repo}/actions", branch=branch, event="push", head_sha=pr["sha"])
            # A push whose workflows GitHub could not start has a run too, with another path.
            started = {run["path"] for run in of_push if run["path"].startswith(".github/workflows/")}
            if started and path not in started:
                return "none", f"it deploys nothing: its push did not start {file}"
        since = [(run, end) for run, end in later if run["created_at"] >= iso(pr["at"])]
        if not since:
            return "waiting", "no deploy has started for it yet"
        run, end = next((one for one in since if one[1] != "cancelled"), since[0])
        url = run["html_url"]
        return {None: ("waiting", f"its deploy is {run['status'].replace('_', ' ')}: {url}"),
                "cancelled": ("waiting", f"its deploy was cancelled, so it waits for the next one: {url}"),
                "unproven": ("unknown", f"nobody looked whether it runs, the step did not run: {url}"),
                "failed": ("failed", f"its last deploy failed: {url}")}[end]
    return {pr["pr"]: say(pr) for pr in prs}, ends


def check(merged, step, keep):
    if not step:
        raise Fail('write `step = "<the name of the step that proves a deploy>"` under [part.github-actions] in your '
                   "settings")
    known, by_repo, ends = keep.get("prs", {}), {}, {}
    said = {pr["pr"]: known[pr["pr"]] for pr in merged if pr["pr"] in known}
    for pr in merged:
        if pr["pr"] not in said:
            by_repo.setdefault("/".join(pr["pr"].split("/")[3:5]), []).append(pr)
    for repo, prs in by_repo.items():
        its, how = look(repo, prs, step, keep.get("runs", {}))
        said |= its
        ends |= how
    return {"live": [{"pr": pr, "state": state, "say": say} for pr, (state, say) in said.items()],
            "keep": {"prs": {pr: one for pr, one in said.items() if one[0] in ("live", "none")}, "runs": ends}}


def main(ask):
    try:
        return check(ask["merged"], ask["settings"].get("step"), ask["keep"])
    except Fail as e:
        return {"error": f"{e}"}
    except (LookupError, TypeError, ValueError, AttributeError) as e:
        return {"error": f"GitHub's answer has a form that this version can't read ({e!r:.150}): update the plugin, "
                         "or report it"}


if __name__ == "__main__":
    print(json.dumps(main(json.load(sys.stdin))))
