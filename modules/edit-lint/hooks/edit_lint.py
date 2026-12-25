#!/usr/bin/env python3
"""PostToolUse: after an Edit/Write, run the one linter that fits the edited file and
hand back to the model, as additionalContext, the findings that the edit caused. Never
blocks; always exits 0; a linter that did not run is said once per session.
Runs on Claude natively and on pi/dsh through their hook runners (same stdin shape)."""
import json
import os
import re
import sys

# subprocess and hashlib are imported where they are used: most edits need no linter, and
# the two are a third of the start-up time.

TOOLS = {"Edit", "Write"}
MAX_CHARS = 4000
SHELLS = {"sh", "bash", "dash", "ksh"}  # shellcheck refuses zsh outright
SHELL_EXTS = {".sh", ".bash", ".ksh"}
JS_EXTS = {".js", ".mjs", ".cjs"}
TS_EXTS = {".ts", ".mts", ".cts"}
# JSX in a .js file parses under these projects' bundlers but is a syntax error to `node --check`.
JSX_DEPS = ("react", "preact", "solid-js")
# Datree's catalog covers the CRDs a homelab cluster runs (Argo CD, cert-manager, CNPG, ...).
CRD_SCHEMAS = ("https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/"
               "{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json")


def cache_dir(*parts):
    d = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "edit-lint", *parts)
    os.makedirs(d, exist_ok=True)
    return d


def find_up(start, name):
    d = start
    while True:
        if os.path.exists(os.path.join(d, name)):
            return os.path.join(d, name)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def shebang(path):
    try:
        with open(path, "rb") as f:
            first = f.readline(200).decode("utf-8", "replace")
    except OSError:
        return None
    if not first.startswith("#!"):
        return None
    words = [w for w in first[2:].split() if not w.startswith("-")]
    if not words:
        return None
    interp = os.path.basename(words[0])
    if interp == "env" and len(words) > 1:
        interp = os.path.basename(words[1])
    return interp


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def uses_jsx(path):
    pkg = find_up(os.path.dirname(path), "package.json")
    if not pkg:
        return False
    try:
        data = json.loads(read(pkg))
    except ValueError:
        return False
    deps = {**data.get("dependencies", {}), **data.get("devDependencies", {}), **data.get("peerDependencies", {})}
    if any(d in deps for d in JSX_DEPS):
        return True
    package = os.path.dirname(pkg)
    return package != os.sep and uses_jsx(package)  # a workspace can declare it in its root only


def pick(path, in_claude):
    """(label, argv, cwd, finding_codes, output_filter, old_argv) for the edited file, or None.
    old_argv lints the text from before the edit, given on stdin; None when the linter cannot."""
    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    parts = path.split(os.sep)
    d = os.path.dirname(path)

    if ext in SHELL_EXTS or (ext == "" and shebang(path) in SHELLS):
        if shebang(path) not in (None, *SHELLS):
            return None  # e.g. a .sh file with a zsh shebang
        cmd = ["shellcheck", "-f", "gcc", "-S", "warning"]
        return "shellcheck", [*cmd, path], d, {1}, None, [*cmd, "-"]

    if ext in (".yml", ".yaml"):
        if len(parts) >= 3 and parts[-3:-1] == [".github", "workflows"]:
            root = os.path.dirname(os.path.dirname(d))
            cmd = ["actionlint", "-no-color", "-oneline"]
            return "actionlint", [*cmd, path], root, {1}, None, [*cmd, "-stdin-filename", path, "-"]
        text = read(path)
        if re.search(r"(?m)^apiVersion:\s*\S", text) and re.search(r"(?m)^kind:\s*\S", text):
            if "{{" in text:
                return None  # Helm/Jinja template: not valid YAML until rendered
            cmd = ["kubeconform", "-ignore-missing-schemas", "-cache", cache_dir("kubeconform"),
                   "-schema-location", "default", "-schema-location", CRD_SCHEMAS]
            return ("kubeconform", [*cmd, path], d, {1},
                    lambda line: "could not find schema" not in line and "failed downloading" not in line, [*cmd, "-"])
        return None

    # Claude gets JS/TS diagnostics from the typescript-lsp plugin; don't double-report there.
    if in_claude:
        return None
    if ext in JS_EXTS:
        if uses_jsx(path):
            return None
        return "node --check", ["node", "--check", path], d, {1}, None, None
    if ext in TS_EXTS:
        path = os.path.realpath(path)  # tsc names files by their real path
        tsconfig = find_up(os.path.dirname(path), "tsconfig.json")
        if not tsconfig:
            return None
        root = os.path.dirname(tsconfig)
        # a monorepo has it only in its root
        tsc = find_up(root, os.path.join("node_modules", ".bin", "tsc")) or "tsc"
        import hashlib
        info = os.path.join(cache_dir("tsc"), hashlib.sha1(root.encode()).hexdigest()[:16] + ".tsbuildinfo")
        rel = os.path.relpath(path, root)
        return ("tsc", [tsc, "--noEmit", "--pretty", "false", "-p", tsconfig,
                        "--incremental", "--tsBuildInfoFile", info, "--listFiles"],
                root, {1, 2}, lambda line: line.startswith(rel + "("), None)
    return None


# The edit waits for the hook, so every second here is felt per edit.
TIMEOUT = 5
TIMEOUTS = {"tsc": 25}


def text_before(ev, after):
    """The file as it was before this edit, or None when that is unknown or it is a new file."""
    resp, inp = ev.get("tool_response"), ev["tool_input"]
    if isinstance(resp, dict):  # Claude
        return resp.get("originalFile")
    for e in reversed(inp.get("edits") or [inp]):  # pi and dsh send the result as text: undo the edit
        new = e.get("new_string")
        if not new or after.count(new) != 1:
            return None
        after = after.replace(new, e.get("old_string") or "")
    return after


def caused_by_edit(lines, after, old_lines, before):
    """Drop the findings that the text before the edit already had. A finding is known by its message
    and the text of its line, because line numbers move. An `error` of shellcheck stays: the script
    is broken until it is gone."""
    def key(ln, src):
        m = re.match(r"(\d+):(?:\d+:)? ?(.*)", ln)
        if not m:
            return ln.split(" - ", 1)[-1]  # kubeconform: "<file> - <resource> <problem>"
        n, msg = int(m[1]), m[2]
        # actionlint names places in its messages; those of a script count from below its `run: |`
        script = re.search(r" in this script: (?:SC\d+:\w+:)?(\d+):\d+", msg)
        if script and re.search(r"\|[-+\d]*\s*(#.*)?$", src[n - 1]):
            n += int(script[1])
        return re.sub(r"\d+(:|,col:)\d+", "", msg), src[n - 1].strip() if n <= len(src) else ""
    src, old_src = after.split("\n"), before.split("\n")
    known = [key(ln, old_src) for ln in old_lines]
    kept = []
    for ln in lines:
        k = key(ln, src)
        if k in known and ": error: " not in ln:
            known.remove(k)
        else:
            kept.append(ln)
    return kept


def missed_by_tsc(lines, keep, path):
    """Why tsc says nothing about this file although it ran, or None: its settings decide what it checks."""
    own = [ln for ln in lines if keep(ln)]
    if own:
        packages = any(re.search(r"error TS2307: Cannot find module '[^./]|install type definitions for node", ln) for ln in own)
        if packages and not find_up(os.path.dirname(os.path.realpath(path)), "node_modules"):
            return "cannot see the packages of this project (no node_modules)"
        return None
    settings = next((ln for ln in lines if re.match(r"([^(]*\.json\(\d+,\d+\): )?error TS", ln)), None)
    if settings:
        return f"found a problem in the project's settings ({settings[:200]})"
    if os.path.realpath(path) not in lines:
        return "found that the nearest tsconfig.json leaves this file out"
    return None


def not_linted(ev, label, why, path):
    """Said once per session and linter, so that silence is not read as "clean"."""
    marker = re.sub(r"\W+", "-", f"{ev.get('session_id')}-{label}")
    try:
        open(os.path.join(cache_dir("not-linted"), marker), "x").close()
    except FileExistsError:
        return None
    return f"edit-lint: {label} {why}, so {path} was not linted (said once per session; no action needed)."


def lint(ev):
    if ev.get("tool_name") not in TOOLS:
        return None
    fp = (ev.get("tool_input") or {}).get("file_path")
    if not fp:
        return None
    if not os.path.isabs(fp):
        fp = os.path.join(ev.get("cwd") or os.getcwd(), fp)
    fp = os.path.abspath(fp)
    if not os.path.isfile(fp):
        return None
    # the result is an object on Claude; CLAUDECODE is also set in a pi or dsh that a Claude session started
    choice = pick(fp, in_claude=isinstance(ev.get("tool_response"), dict))
    if not choice:
        return None
    label, argv, cwd, finding_codes, keep, old_argv = choice
    import subprocess
    opts = {"cwd": cwd, "encoding": "utf-8", "errors": "replace"}
    seconds = TIMEOUTS.get(label, TIMEOUT)
    after = read(fp) if old_argv else ""
    before = text_before(ev, after) if old_argv else None
    try:
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **opts)
    except OSError:
        return not_linted(ev, label, "is not installed", fp)
    old_out = ""
    try:
        if before is not None:  # runs beside the first one, so the edit waits no longer
            old_out = subprocess.run(old_argv, input=before, capture_output=True, timeout=seconds, **opts).stdout
        out, err = p.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()  # not communicate(): a child of the linter can hold the pipes open
        return not_linted(ev, label, f"took longer than {seconds} s", fp)
    if label == "tsc" and p.returncode in (0, *finding_codes):
        why = missed_by_tsc((out + err).splitlines(), keep, fp)
        if why:
            return not_linted(ev, label, why, fp)
    if p.returncode == 0:
        return None
    def split(text):
        """Its lines, "<path>:<line>:<column>: message" without the path, which the message says once."""
        found = [ln for ln in text.splitlines() if ln.strip()]
        return [re.sub(r"^.*?:(?=\d+:)", "", ln) for ln in found] if old_argv else found
    lines = split(out + err)
    if p.returncode not in finding_codes:
        why = f"failed (exit {p.returncode}{': ' + lines[0][:200] if lines else ''})"
        return not_linted(ev, label, why, fp)
    if keep:
        lines = [ln for ln in lines if keep(ln)]
        if not lines and label == "kubeconform":
            return not_linted(ev, label, "could not download the schema", fp)
    scope = ""
    if before is not None:
        lines = caused_by_edit(lines, after, split(old_out), before)
        scope = " that this edit caused or left broken"
    if not lines:
        return None
    out = "\n".join(lines)
    if len(out) > MAX_CHARS:
        out = out[:MAX_CHARS] + "\n… (truncated)"
    return f"edit-lint: {label} reported issues in {fp}{scope} — fix them before moving on:\n{out}"


def main():
    try:
        msg = lint(json.load(sys.stdin))
    except Exception:
        return 0  # fail open: a linter hook must never break an edit
    if msg:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": msg}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
