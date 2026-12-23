"""What `prepare` tells the reviewers beside the diff. Standard library only, Python 3.9.

pr_facts.py questions <diff.patch>
    The extra questions this diff raises, as Markdown. Prints nothing when it raises none.
pr_facts.py libraries <checkout> <worktree> <changed_files.txt> <out.md>
    The libraries the changed files import: the version installed in the checkout beside the one
    the PR locks. Prints each folder that holds their source.
"""
import re
import subprocess
import sys
from pathlib import Path

CODE = re.compile(r"\.(py|tsx?|jsx?|mjs|go|rb|java|kt|rs|php|cs)$")
TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|e2e|fixtures|stories|__mocks__)/|(^|/)(test_|conftest)|[._](test|spec|stories)\.")
GENERATED = re.compile(r"(^|/)(migrations|versions|generated|__generated__)/|(^|/)__init__\.py$")
TEST_NAME = re.compile(r"""^\s*(?:async )?def (test_\w+)|^func (Test\w+)|^\s*(?:it|test)(?:\.\w+)?\(\s*(['"`].+?['"`])""")
SQL = re.compile(r"\b(SELECT|INSERT INTO|UPDATE|DELETE FROM|JOIN|WHERE|GROUP BY|ORDER BY|LIMIT)\s")
ORM = re.compile(r"\.(query|filter|filter_by|outerjoin|where|order_by|group_by|select_from)\(|(?<![\w.])select\(")
ENTRY = re.compile(
    r"@[\w.]+\.(get|post|put|patch|delete|route|websocket)\(|@(\w+\.)*tool\b|\badd_api_route|\badd_url_rule|\binclude_router"
    r"|<Route\s|\b(app|router)\.(get|post|put|patch|delete)\(|class \w+\(.*(Mutation|APIView|ViewSet|BaseTool)[,)]"
)


def changed_lines(diff):
    """(sign, path, text) of each added and removed line, and the paths of the new files."""
    lines, new, path, in_hunk, is_new = [], [], "", False, False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            in_hunk = is_new = False
        elif in_hunk and line[:1] in ("+", "-"):
            lines.append((line[0], path, line[1:]))
        elif line.startswith("@@"):
            in_hunk = True
        elif not in_hunk and line.startswith("new file mode"):
            is_new = True
        elif not in_hunk and line.startswith(("--- a/", "+++ b/")):
            path = line[6:]
            if is_new:
                new.append(path)
    return lines, new


def listed(names, most=5):
    names = list(dict.fromkeys(names))
    return ", ".join(f"`{n}`" for n in names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def questions(diff):
    lines, new = changed_lines(diff)
    tests = {sign: [next(filter(None, m.groups())) for s, _, text in lines if s == sign and (m := TEST_NAME.match(text))] for sign in "+-"}
    gone = [name for name in tests["-"] if name not in tests["+"]]
    before = {text.strip() for sign, _, text in lines if sign == "-"}
    added = [(path, text) for sign, path, text in lines if sign == "+" and not TEST_PATH.search(path) and text.strip() not in before]
    queries = [path for path, text in added if (CODE.search(path) or path.endswith(".sql")) and SQL.search(text) or path.endswith(".py") and ORM.search(text)]
    entries = [path for path, text in added if CODE.search(path) and ENTRY.search(text)]
    homes = [path for path in new if CODE.search(path) and not TEST_PATH.search(path) and not GENERATED.search(path)]
    return [
        text.format(listed(found))
        for found, text in (
            (gone, "**Tests are gone or renamed:** {}. What did each one hold? Name the test that holds it now, or the reason in this PR why that behaviour may go."),
            (queries, "**A query changed** in {}. What does it cost at the largest real size: the rows it reads, the index that serves its filter and its order, and whether it runs once or once per item of a list that grows?"),
            (entries, "**A route or tool is new or changed** in {}. Which guard runs before it (sign-in, permission, tenant)? Cite it. Does the page, menu or tool list that offers it let in the same people as that guard?"),
            (homes, "**New code files:** {}. Does this logic belong there? Look for the module that already does this job or part of it: a second copy, or logic in the wrong layer, is a finding."),
        )
        if found
    ]


# ── libraries ──
PY_LOCK = r'name = "{0}"\nversion = "([^"]+)"'
KINDS = {  # suffixes: (where the installed packages are, {lock file: how it writes a package's version})
    (".py",): (".venv/lib/python*/site-packages", {"uv.lock": PY_LOCK, "poetry.lock": PY_LOCK}),
    (".ts", ".tsx", ".js", ".jsx", ".mjs"): (
        "node_modules",
        {
            "bun.lock": r'"{0}": \["{0}@(\d[^"]*)"',
            "pnpm-lock.yaml": r"^  '?{0}@(\d[^'(:]*)",
            "package-lock.json": r'"node_modules/{0}": \{{\s*"version": "([^"]+)"',
            "yarn.lock": r'^"?{0}@[^\n]*:\n  version:? "?([^"\n]+)',
        },
    ),
}
PY_IMPORT = re.compile(r"^\s*(?:from ([A-Za-z_][\w.]*) import ([\w, ]*)|import ([A-Za-z_][\w.]*))", re.M)
JS_IMPORT = re.compile(r"""(?:\bfrom|\brequire\(|\bimport\(?)\s*['"]((?:@[^/'"]+/)?[^./'"][^/'"]*)""")


def nearest(roots, folder, patterns):
    """The first match of a pattern in `folder` or a folder above it, in any of the roots."""
    for at in (folder, *folder.parents):
        for root in roots:
            for pattern in patterns:
                for found in sorted((root / at).glob(pattern)):
                    return found
    return None


def python_index(env):
    """{module path, up to three folders deep: {(distribution, version)}} of a site-packages."""
    index = {}
    for record in env.glob("*.dist-info/RECORD"):
        origin = record.with_name("direct_url.json")
        if origin.is_file() and '"file:' in origin.read_text():
            continue  # the repository's own package: its source is in the worktree
        name, _, version = record.parent.name[: -len(".dist-info")].rpartition("-")
        for line in record.read_text(errors="replace").splitlines():
            parts = line.split(",")[0].split("/")
            parts[-1] = parts[-1].split(".")[0]
            for depth in range(1, min(len(parts), 3) + 1):
                index.setdefault("/".join(parts[:depth]), set()).add((name, version))
    return index


def python_libraries(env, texts):
    index, found = python_index(env), set()
    for text in texts:
        for module, names, plain in PY_IMPORT.findall(text):
            base = (module or plain).replace(".", "/")
            for wanted in [f"{base}/{n.split()[0]}" for n in names.split(",") if n.strip()] or [base]:
                parts = wanted.split("/")
                hits = next((h for end in range(len(parts), 0, -1) if (h := index.get("/".join(parts[:end])))), set())
                if len(hits) <= 2:  # more: a namespace that many distributions share
                    found |= hits
    return found


def node_libraries(env, texts):
    found = set()
    for name in {name for text in texts for name in JS_IMPORT.findall(text)}:
        manifest = env / name / "package.json"
        # A manifest outside node_modules is the repository's own package.
        if manifest.is_file() and "node_modules" in manifest.resolve().parts and (version := re.search(r'"version":\s*"([^"]+)"', manifest.read_text(errors="replace"))):
            found.add((name, version[1]))
    return found


def libraries(checkout, worktree, changed):
    """(environment, [(library, installed version, [locked versions])]) for each one in use."""
    # A review may start in a worktree without dependencies; the main one often has them.
    main = subprocess.run(["git", "-C", str(checkout), "worktree", "list", "--porcelain"], capture_output=True, text=True).stdout
    roots = [checkout, Path(main.partition("\n")[0].partition(" ")[2] or checkout)]
    use = {}
    for path in map(Path, changed):
        kind = next((k for k in KINDS if path.suffix in k), None)
        if kind and (worktree / path).is_file() and (env := nearest(roots, path.parent, [KINDS[kind][0]])):
            lock = nearest([worktree], path.parent, KINDS[kind][1])
            use.setdefault((env, lock, kind), []).append((worktree / path).read_text(errors="replace"))
    for (env, lock, kind), texts in use.items():
        rows = []
        locked = lock.read_text(errors="replace") if lock else ""
        for name, version in sorted((python_libraries if ".py" in kind else node_libraries)(env, texts)):
            key = re.sub(r"[-_.]+", "-", name).lower() if ".py" in kind else name
            pins = re.findall(KINDS[kind][1][lock.name].format(re.escape(key)), locked, re.M) if lock else []
            rows.append((name, version, list(dict.fromkeys(pins))))
        if rows:
            yield env, rows


def write_libraries(checkout, worktree, changed, out):
    text = []
    for env, rows in libraries(checkout, worktree, changed):
        print(env)
        text += [f"## Source in `{env}`", ""]
        for name, version, pins in rows:
            state = "same as the PR locks" if version in pins else f"but the PR locks {' or '.join(pins)}: this source is another version" if pins else "no locked version found"
            text.append(f"- {name} {version}, {state}")
        text.append("")
    out.write_text("# Libraries the changed files import\n\n" + ("\n".join(text) or "None is installed where this review was started.\n"))


if __name__ == "__main__":
    command, *args = sys.argv[1:]
    if command == "questions":
        found = questions(Path(args[0]).read_text(errors="replace"))
        if found:
            print("## Questions this diff raises\n\nAnswer each from the code. A bad answer is a finding; a good one needs no mention.\n")
            print("\n".join(f"- {q}" for q in found))
    else:
        write_libraries(Path(args[0]), Path(args[1]), Path(args[2]).read_text().splitlines(), Path(args[3]))
