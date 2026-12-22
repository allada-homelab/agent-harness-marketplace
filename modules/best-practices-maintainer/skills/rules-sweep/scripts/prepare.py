#!/usr/bin/env python3
"""Pin a domain's upstream sources and shard them for the rules-sweep workflow.

Usage:
    python3 -I prepare.py <domains/NAME.json> <work-dir> <rules-dir> [--delta] [source=ref ...]

Each source in the descriptor is sparse-cloned into <work-dir>/src/<name> at its
ref: "latest-tag" (the highest <tag_prefix>X.Y.Z tag), "default" (the default
branch) or an explicit tag or branch, which a `source=ref` argument overrides.
The docs are then packed into shards of about TARGET_LINES; a longer file is
split into line ranges at blank lines. Prints the workflow's `args` as JSON.

--delta packs only what changed since the rule set was last checked. Each
source's base is the `checked` pin of the same repo in <rules-dir>/upstream.json:
a release (`1.2.3`, read as the tag <tag_prefix>1.2.3) or a commit (`main@<sha>`).
A source with no such pin is skipped and named on stderr; a later full run pins it.
A docs file that changed between the base and the new ref is packed as its
unified diff, written under <work-dir>/delta/. A source's `changelog` files are
read only in delta mode, and only their release sections newer than the base
and no newer than the new ref.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

TARGET_LINES = 1800  # one reader can hold a shard this size and still quote line numbers
DOC_SUFFIXES = (".md", ".mdx", ".rst", ".json")
RELEASE = re.compile(r"^#{1,6}\s+\[?v?(\d+(?:\.\d+)+)")  # "## 0.14.0", "## [1.14.0] - date", "## v0.11.0"
# An upstream.json `checked` pin, as best-practices tools/rules.py reads it (VERSION_RE, BRANCH_RE there).
PIN_RELEASE = re.compile(r"^(\d+(?:\.\d+)*)\+?$")
PIN_COMMIT = re.compile(r"^[\w./-]+@([0-9a-f]{7,40})$")


def git(*args: str, cwd: Path | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def latest_tag(repo: str, prefix: str) -> str:
    pattern = re.compile(rf"^{re.escape(prefix)}(\d+)\.(\d+)\.(\d+)$")
    tags = []
    for line in git("ls-remote", "--tags", "--refs", repo).splitlines():
        m = pattern.match(line.split("refs/tags/", 1)[1])
        if m:
            tags.append((tuple(map(int, m.groups())), m.group(0)))
    if not tags:
        sys.exit(f"prepare.py: no {prefix}X.Y.Z tag in {repo}")
    return max(tags)[1]


def fetch(src: dict, dest: Path, ref: str, delta: bool) -> tuple[str, str]:
    if ref == "latest-tag":
        ref = latest_tag(src["repo"], src.get("tag_prefix", ""))
    clone = ["clone", "-q", "--filter=blob:none", "--no-checkout"]
    if not (src.get("history") or delta):  # a delta needs the base commit too
        clone += ["--depth", "1"]
    if ref != "default":
        clone += ["--branch", ref]
    git(*clone, src["repo"], str(dest))
    git("sparse-checkout", "set", "--no-cone", *(f"/{p}" for p in src["paths"] + src.get("changelog", [])), cwd=dest)
    git("checkout", "-q", cwd=dest)
    if ref == "default":
        ref = git("rev-parse", "--abbrev-ref", "HEAD", cwd=dest)
    return ref, git("rev-parse", "HEAD", cwd=dest)


def is_doc(src: dict, rel: str) -> bool:
    """A docs file the sweep reads: a listed file, or a docs suffix under a listed directory; never excluded or a changelog."""
    if rel.startswith(tuple(src.get("exclude", []))) or rel in src.get("changelog", []):
        return False
    return rel in src["paths"] or (
        Path(rel).suffix in DOC_SUFFIXES and any(rel.startswith(p.rstrip("/") + "/") for p in src["paths"])
    )


def doc_files(src: dict, dest: Path) -> list[Path]:
    found = []
    for p in src["paths"]:
        target = dest / p
        if target.is_file():
            found.append(target)
        elif target.is_dir():
            found += [f for f in target.rglob("*") if f.is_file()]
        else:
            sys.exit(f"prepare.py: {src['name']}: path {p} is not in the checkout")
    return sorted(f for f in found if is_doc(src, f.relative_to(dest).as_posix()))


def ranges(lines: list[str], lo: int = 1, hi: int | None = None) -> list[tuple[int, int]]:
    """1-based inclusive ranges within lines lo..hi of at most about TARGET_LINES, cut at a blank line."""
    out, start, n = [], lo, len(lines) if hi is None else hi
    while start <= n:
        end = min(start + TARGET_LINES - 1, n)
        if end < n:
            for cut in range(end, max(start, end - 200), -1):
                if not lines[cut - 1].strip():
                    end = cut
                    break
        out.append((start, end))
        start = end + 1
    return out


def numbers(release: str) -> tuple[int, ...]:
    return tuple(map(int, release.split(".")))


def same_repo(a: str, b: str) -> bool:
    norm = lambda url: url.rstrip("/").removesuffix(".git")
    return norm(a) == norm(b)


def releases(lines: list[str], base: tuple[int, ...], new: tuple[int, ...] | None) -> list[tuple[int, int]]:
    """Line ranges of the release sections newer than base and no newer than new (no upper bound when None)."""
    heads = [(i, numbers(m.group(1))) for i, line in enumerate(lines, 1) if (m := RELEASE.match(line))]
    starts = [i for i, _ in heads] + [len(lines) + 1]
    spans = []
    for (start, v), nxt in zip(heads, starts[1:]):
        if v > base and (new is None or v <= new):
            if spans and spans[-1][1] == start - 1:
                spans[-1] = (spans[-1][0], nxt - 1)
            else:
                spans.append((start, nxt - 1))
    return spans


def changed_docs(src: dict, dest: Path, base_sha: str, out: Path) -> list[tuple[str, Path]]:
    """(path in the checkout, its diff file) for every docs file that changed since base_sha."""
    text = git("diff", "--no-color", "-M", "-U5", base_sha, "HEAD", "--", *src["paths"], cwd=dest)
    found = []
    for chunk in re.split(r"(?m)^(?=diff --git )", text):
        new = re.search(r"(?m)^\+\+\+ b/(.+)$", chunk) or re.search(r"(?m)^--- a/(.+)$", chunk)
        if not new or "\n@@ " not in chunk or not is_doc(src, new.group(1)):
            continue  # a pure rename, a mode change or not a docs file
        diff = out / src["name"] / f"{new.group(1)}.diff"
        diff.parent.mkdir(parents=True, exist_ok=True)
        diff.write_text(chunk.rstrip("\n") + "\n", encoding="utf-8")
        found.append((new.group(1), diff))
    return found


def main() -> None:
    delta = "--delta" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--delta"]
    if len(args) < 3:
        sys.exit(__doc__)
    domain_file, work, rules_dir = Path(args[0]), Path(args[1]).resolve(), Path(args[2]).resolve()
    overrides = dict(a.split("=", 1) for a in args[3:])
    domain = json.loads(domain_file.read_text())
    pins = json.loads((rules_dir / "upstream.json").read_text())["sources"] if delta else []
    root = work / "src"
    root.mkdir(parents=True, exist_ok=True)

    sources, pieces, versions = [], [], {}
    for src in domain["sources"]:
        checked = next((p.get("checked", "") for p in pins if same_repo(p.get("repo", ""), src["repo"])), "")
        release, commit = PIN_RELEASE.match(checked), PIN_COMMIT.match(checked)
        dest, prefix = root / src["name"], src.get("tag_prefix", "")
        if delta and not (release or commit):
            ref = overrides.pop(src["name"], src["ref"])
            versions[src["name"]] = (latest_tag(src["repo"], prefix) if ref == "latest-tag" else ref).removeprefix(prefix)
            print(f"prepare.py: --delta: skipping {src['name']}: {rules_dir}/upstream.json has no checked release or commit for {src['repo']}", file=sys.stderr)
            continue
        ref, sha = fetch(src, dest, overrides.pop(src["name"], src["ref"]), delta)
        sources.append({"name": src["name"], "repo": src["repo"], "ref": ref, "sha": sha})
        versions[src["name"]] = ref.removeprefix(prefix)
        if not delta:
            for f in doc_files(src, dest):
                text = f.read_text(encoding="utf-8").splitlines()
                pieces += [{"path": f.relative_to(root).as_posix(), "start": s, "end": e} for s, e in ranges(text)]
            continue

        if src.get("changelog") and not release:
            sys.exit(f"prepare.py: --delta: {src['name']}: a changelog needs a release base, not {checked!r}")
        base = prefix + release.group(1) if release else commit.group(1)
        try:
            base_sha = git("rev-parse", "--verify", f"{base}^{{commit}}", cwd=dest)
        except subprocess.CalledProcessError:
            sys.exit(f"prepare.py: --delta: {src['name']}: base {base} (checked {checked!r}) is not a tag or commit")
        sources[-1] |= {"base": base, "base_sha": base_sha}
        for rel, diff in changed_docs(src, dest, base_sha, work / "delta"):
            text = diff.read_text(encoding="utf-8").splitlines()
            pieces += [{"path": f"{src['name']}/{rel}", "diff": str(diff), "start": s, "end": e} for s, e in ranges(text)]
        new = versions[src["name"]] if PIN_RELEASE.match(versions[src["name"]]) else None  # None: a branch, no upper bound
        for log in src.get("changelog", []):
            text = (dest / log).read_text(encoding="utf-8").splitlines()
            for lo, hi in releases(text, numbers(release.group(1)), new and numbers(new)):
                pieces += [{"path": f"{src['name']}/{log}", "start": s, "end": e} for s, e in ranges(text, lo, hi)]
    if overrides:
        sys.exit(f"prepare.py: unknown source(s): {', '.join(overrides)}")
    if not pieces:
        sys.exit("prepare.py: no docs to read" + (" changed since the base" if delta else ""))

    shards, current, size = [], [], 0
    for piece in pieces:
        n = piece["end"] - piece["start"] + 1
        if current and size + n > TARGET_LINES:
            shards.append(current)
            current, size = [], 0
        current.append(piece)
        size += n
    shards.append(current)

    fill = lambda s: s.format(**versions)  # "{uv}" in a descriptor string becomes the pinned version
    json.dump({
        "domain": domain["domain"],
        "mode": "delta" if delta else "full",
        "subject": domain["subject"],
        "out_of_scope": domain["out_of_scope"],
        "live": fill(domain["live"]),
        "floors": fill(domain["floors"]),
        "root": str(root),
        "sources": sources,
        "shards": [{"id": f"s{i:02d}", "files": files} for i, files in enumerate(shards, 1)],
        # One directory per topic, one <ID>--<slug>.md per rule (best-practices CONVENTIONS.md).
        "topics": sorted(p.name for p in (rules_dir / "references").iterdir() if p.is_dir() and not p.name.startswith(".")),
        "rulesDir": str(rules_dir),
        "outDir": str(work / "out"),
    }, sys.stdout, indent=1)
    print()


main()
