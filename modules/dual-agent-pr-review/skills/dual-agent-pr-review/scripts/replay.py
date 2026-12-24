"""dual-review replay: gives old PRs, where the answers to the comments are known, to another model or with another brief, and
counts what it finds again. It costs what reviews cost, so without --go it only says the price."""

import json
import re
import shlex
import shutil
import statistics
import subprocess
from datetime import datetime
from pathlib import Path

import review
import score

# What `prepare` wrote before anyone reviewed. The other files of a run hold the answers, so the reviewer must not get them.
SNAPSHOT = ("pr.json", "diff.patch", "changed_files.txt", "comments.json", "comments.md", "comments.live.json", "comments.live.md", "related_prs.md",
            "libraries.md", "checks.md", "context_repos.txt", "prior.md", "delta.patch", "diff_scope_mismatch.txt")
KINDS = {"fixed": "right", "agreed": "right", "declined": "declined"}


def known(runs):
    """{run: {"right", "declined", "missed": comments}} for the runs with an answer."""
    posted, missed = score.read(runs)
    answers = {run: {"right": [], "declined": [], "missed": []} for run in runs}
    for comment, run in posted:
        if score.outcome(comment) in KINDS:
            answers[run][KINDS[score.outcome(comment)]].append(comment)
    for comment, run in missed:
        answers[run]["missed"].append(comment)
    return {run: kinds for run, kinds in answers.items() if any(kinds.values())}


def price(side, model, effort, runs, count):
    """What `count` rounds will use, from the old first rounds of this model at this effort."""
    used = []
    for run in runs:
        for old in run.models:
            if (old == "codex") != (side == "codex") or model not in run.models[old] or run.efforts[old] != effort:
                continue
            if side == "codex":
                log = run.dir / "round1/codex.log"
                tokens = re.findall(r"^tokens used\n([\d,]+)$", log.read_text(errors="replace"), re.M) if log.exists() else []
                used += [int(tokens[-1].replace(",", ""))] if tokens else []
            else:
                used += filter(None, [run.read(f"round1/{old}.raw.json").get("total_cost_usd")])
    if not used:
        return f"not known, since no old review was done by {model} at {effort} effort"
    each = statistics.median(used)
    return f"about {f'{each * count:,.0f} tokens of the Codex limit' if side == 'codex' else f'${each * count:.2f}'}, going by {len(used)} old reviews"


def checkout(run, repo, tree):
    """Checks the reviewed commit of an old PR out; False when nobody has that commit any more."""
    git, head = ["git", "-C", repo], run.pr["headRefOid"]
    if subprocess.run([*git, "cat-file", "-e", head], check=False, capture_output=True).returncode:
        subprocess.run([*git, "fetch", "-q", "origin", f"pull/{run.pr['number']}/head"], check=False, capture_output=True)
    return not subprocess.run([*git, "-c", "core.hooksPath=/dev/null", "worktree", "add", "-q", "--detach", str(tree), head], check=False).returncode


def again(run, repo, tree, folder, side, model, effort, brief):
    """The findings of one old PR by the new reviewer and what they cost, or None when it gave none."""
    (folder / "round1").mkdir(parents=True)
    for name in SNAPSHOT:
        if (run.dir / name).exists():
            shutil.copy(run.dir / name, folder)
    who, peer = ("PEER", "codex") if side == "codex" else ("CLAUDE", "sonnet")  # `run` wants the peer to work, even for --only claude
    changed = {"RUN_DIR": folder, "SRC_REPO": repo, "WORKTREE": tree, "PEER": peer, f"{who}_MODEL": model, f"{who}_EFFORT": effort}
    kept = [line for line in (run.dir / "config.env").read_text().splitlines() if line.split("=")[0] not in changed]
    (folder / "config.env").write_text("\n".join([*kept, *(f"{key}={shlex.quote(str(value))}" for key, value in changed.items())]) + "\n")

    def moved(name):
        return (run.dir / "round1" / name).read_text().replace(str(run.dir), str(folder))

    if brief:
        (folder / "values.json").write_text(moved("values.json"))
        filled = review.script("render", brief, folder, "--from", folder / "values.json", capture_output=True)
        if filled.returncode:
            review.stop(filled.stderr)
        prompt = filled.stdout
    else:
        prompt = moved("claude.prompt.md")
    (folder / "round1" / f"{side}.prompt.md").write_text(prompt)
    ended = review.script("run", "--only", side, folder, "round1", "findings", capture_output=True)
    if not (folder / "round1" / f"{side}.status").exists():
        review.stop(ended.stderr)
    status = (folder / "round1" / f"{side}.status").read_text().strip()
    print(f"{run.pr['url']}: {status} · {folder}", flush=True)
    if not status.startswith("ok") or "peer: " in status:  # a stand-in answered, not the model that is tried
        return None
    new = score.Review(folder)
    return new.findings[side], new.read(f"round1/{side}.raw.json").get("total_cost_usd") or 0


def count(findings, kinds):
    """How many comments of each kind these findings hit, and how many findings hit none."""
    hits = [sum(any(score.near(f, comment) for f in findings) for comment in kinds[kind]) for kind in ("right", "declined", "missed")]
    return [*hits, sum(not any(score.near(f, comment) for comments in kinds.values() for comment in comments) for f in findings)]


def replay(side, model, effort, brief, days, last, go):
    model, effort = model or review.SETTINGS[f"{side}_model"], effort or review.SETTINGS[f"{side}_effort"]
    repo = subprocess.run(["git", "rev-parse", "--show-toplevel"], check=False, capture_output=True, text=True).stdout.strip()
    if not repo or (brief and not Path(brief).is_file()):
        review.stop("run this in a checkout of the PRs' repository" if not repo else f"no such brief: {brief}")
    owner_repo = review.gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner").strip()
    every = score.reviews(days)
    answers = known([run for run in every if f"/{owner_repo}/pull/" in run.pr["url"]])
    # The newest first. A brief can be filled again only where `prepare` kept its values.
    chosen = [run for run in reversed(list(answers)) if (run.dir / "round1" / ("values.json" if brief else "claude.prompt.md")).exists()][:last]
    if not chosen:
        review.stop(f"no review of {owner_repo} from the last {days} days has an answer on GitHub and can be run again")
    print(f"\n{len(chosen)} old reviews of {owner_repo}, once more by {model}/{effort}{f' with the brief {brief}' if brief else ''}. "
          f"Price: {price(side, model, effort, every, len(chosen))}.")
    if not go:
        print("Nothing was started. Add --go once the user agreed to the price.")
        return
    table, spent = {}, 0
    for run in chosen:
        folder = review.RUNS.parent / "replays" / f"{datetime.now():%Y%m%d-%H%M%S}-{run.dir.name}"
        # Not inside the folder of the run: `run` takes a read there for a read of the PR's papers, not of its code.
        tree = Path(review.SETTINGS["worktrees"]) / "replay" / folder.name
        if not checkout(run, repo, tree):
            print(f"{run.pr['url']}: left out, its commit is gone")
            continue
        try:
            result = again(run, repo, tree, folder, side, model, effort, brief)
        finally:
            subprocess.run(["git", "-C", repo, "worktree", "remove", "--force", str(tree)], check=False)
        if not result:
            print("It gave no result, so the replay stops here.")
            break
        spent += result[1]
        for who, findings in ((f"now: {model}/{effort}", result[0]), *((f"then: {run.models[s]}", found) for s, found in run.findings.items())):
            table[who] = [a + b for a, b in zip(table.get(who, [0] * 4), count(findings, answers[run]))]
            table[who, "of"] = [a + len(b) for a, b in zip(table.get((who, "of"), [0] * 3), answers[run].values())]
    print(f"\n{'':<34}{'right':>12}{'declined':>12}{'missed then':>14}{'other findings':>16}")
    for who in [who for who in table if isinstance(who, str)]:
        hits = [f"{hit} of {of}" for hit, of in zip(table[who], table[who, "of"])]
        print(f"{who:<34}{hits[0]:>12}{hits[1]:>12}{hits[2]:>14}{table[who][3]:>16}")
    print(f"\nright: it was fixed or agreed to. A comment counts as found when a finding is within {score.NEAR} lines of it. "
          f"Read the other findings yourself.{f' It cost ${spent:.2f}.' if spent else ''}")
