#!/usr/bin/env bash
# Everything this repo can verify about itself, in one command. CI runs exactly this.
#
#   bin/check.sh            # full gate
#   bin/check.sh --no-node  # skip the Node test suites (no pnpm on this box)
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

fail=0
node_tests=1
[ "${1:-}" = "--no-node" ] && node_tests=0
step() { printf '\n== %s\n' "$1"; }
py() { uv run --with pyyaml --python 3.12 python "$@"; }

step "modules/index.yaml is current"
uv run --script bin/render-index.py --check || fail=1

step "modules/*/plugin.json (Agent Plugins v1 manifests) are current and valid"
uv run --script bin/render-plugin-manifests.py --check || fail=1

step "module mcp.json manifests are valid and .mcp.json is current"
uv run --script bin/render-plugin-manifests.py --check-mcp || fail=1

step "best-practices: rule indexes are current; the rule library passes its lint"
uv run --script modules/best-practices/tools/rules.py render --check || fail=1
uv run --script modules/best-practices/tools/rules.py lint || fail=1

step "every skill satisfies the portable contract"
uv run --script bin/lint-skills.py || fail=1

step "the contract rejects a deliberately non-portable skill"
# The lint is only worth trusting if it is known to bite. A fixture that breaks
# five rules at once must fail; if it passes, the gate is decorative.
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bad/skills/renamed" "$tmp/bad/skills/flat"
cat > "$tmp/bad/skills/renamed/SKILL.md" <<'EOF'
---
name: other-name
description: A skill that breaks the contract on purpose.
context: agent
allowed-tools: Bash
---
Run `${CLAUDE_PLUGIN_ROOT}/x.py` and read ~/.agents/lib/thing then ./missing.md
EOF
echo '# no frontmatter' > "$tmp/bad/skills/flat.md"
if uv run --script bin/lint-skills.py "$tmp/bad" >"$tmp/lint.out" 2>&1; then
    echo "  FAIL: lint accepted a non-portable fixture"; cat "$tmp/lint.out"; fail=1
else
    n=$(grep -c FAIL "$tmp/lint.out" || true)
    if [ "$n" -ge 5 ]; then echo "  ok ($n findings on the fixture)"; else echo "  FAIL: only $n findings"; cat "$tmp/lint.out"; fail=1; fi
fi

step "module versions agree (package.json, plugin.json, marketplace entry)"
py - <<'PY' || fail=1
import json, pathlib, sys
bad = 0
mp = json.load(open(".claude-plugin/marketplace.json"))
entries = {p["name"]: p for p in mp["plugins"]}
seen = set()
for mod in sorted(p for p in pathlib.Path("modules").iterdir() if p.is_dir()):
    pkg_path = mod / "package.json"
    if not pkg_path.exists():
        print(f"  FAIL {mod}: no package.json (every module needs one; it carries the version)"); bad += 1; continue
    pkg = json.load(open(pkg_path))
    ver = pkg.get("version")
    if pkg.get("name") != f"@allada-homelab/{mod.name}":
        print(f"  FAIL {mod}: package name {pkg.get('name')!r} != @allada-homelab/{mod.name}"); bad += 1
    if not ver:
        print(f"  FAIL {mod}: package.json has no version"); bad += 1
    plugin = mod / ".claude-plugin" / "plugin.json"
    entry = entries.get(mod.name)
    if plugin.exists():
        seen.add(mod.name)
        pj = json.load(open(plugin))
        if pj.get("name") != mod.name:
            print(f"  FAIL {mod}: plugin.json name {pj.get('name')!r} != {mod.name}"); bad += 1
        if pj.get("version") != ver:
            print(f"  FAIL {mod}: plugin.json version {pj.get('version')} != package.json {ver}"); bad += 1
        if entry is None:
            print(f"  FAIL {mod}: has plugin.json but no marketplace.json entry"); bad += 1
        else:
            if entry.get("version") != ver:
                print(f"  FAIL {mod}: marketplace version {entry.get('version')} != package.json {ver}"); bad += 1
            if entry.get("source") != f"./modules/{mod.name}":
                print(f"  FAIL {mod}: marketplace source {entry.get('source')!r}"); bad += 1
    elif entry is not None:
        print(f"  FAIL {mod}: marketplace entry exists but module has no .claude-plugin/plugin.json"); bad += 1
    # dsh installs a package without a dsh.bundle key as a plain dependency and
    # ignores its patch, so the key and the patch file must come together.
    has_patch, has_key = (mod / "cordis.patch.yml").exists(), pkg.get("dsh", {}).get("bundle", {}).get("patch") == "./cordis.patch.yml"
    # dsh's hook runner discovers hooks/hooks.json only in profile bundles, so a hooks module needs the key too.
    needs = (mod / "skills").is_dir() or (mod / "hooks" / "hooks.json").exists() or "dsh" in pkg
    if has_patch != has_key or (needs and not has_patch):
        print(f"  FAIL {mod}: cordis.patch.yml and package.json dsh.bundle.patch must both be present (skills, hooks or dsh code ⇒ needed)"); bad += 1
for name in entries.keys() - seen:
    print(f"  FAIL marketplace entry {name!r} has no module directory"); bad += 1
print(f"  ok ({len(entries)} Claude plugins)" if not bad else f"  {bad} problem(s)")
sys.exit(1 if bad else 0)
PY

step "root pi manifest agrees with the skill scopes"
py - <<'PY' || fail=1
# pi installs the whole repo, so the root manifest decides what every pi user
# gets. A module whose skills are all scoped away from pi must be excluded there,
# and every extension module must be globbed in.
import json, pathlib, sys, yaml
pkg = json.load(open("package.json"))["pi"]
skills, exts = pkg.get("skills", []), pkg.get("extensions", [])
bad = 0
def fm(p):
    t = p.read_text(); e = t.find("\n---", 4)
    d = yaml.safe_load(t[4:e]) if t.startswith("---\n") and e != -1 else None
    return d if isinstance(d, dict) else {}
for mod in sorted(p for p in pathlib.Path("modules").iterdir() if p.is_dir()):
    sk = list(mod.glob("skills/*/SKILL.md"))
    if sk:
        scopes = [set([h] if isinstance(h, str) else h) if (h := fm(s).get("harness")) else {"claude","pi","dsh"} for s in sk]
        excluded = f"!modules/{mod.name}/**" in skills
        if all("pi" not in sc for sc in scopes) and not excluded:
            print(f"  FAIL {mod}: no skill applies to pi, but the root pi manifest does not exclude it"); bad += 1
        if any("pi" in sc for sc in scopes) and excluded:
            print(f"  FAIL {mod}: has pi-applicable skills but the root pi manifest excludes it"); bad += 1
    if list(mod.glob("extensions/*.ts")) and "modules/*/extensions/*.ts" not in exts:
        print(f"  FAIL {mod}: ships extensions but the root manifest does not glob modules/*/extensions/*.ts"); bad += 1
print("  ok" if not bad else f"  {bad} problem(s)")
sys.exit(1 if bad else 0)
PY

step "hook manifests parse and use contract events"
py - <<'PY' || fail=1
import json, pathlib, sys
bad = 0
events = set(json.load(open("hook-contract/events.json"))["events"])
for hj in sorted(pathlib.Path("modules").glob("*/hooks/hooks.json")):
    try:
        h = json.load(open(hj))["hooks"]
    except Exception as e:
        print(f"  FAIL {hj}: {e}"); bad += 1; continue
    for event, groups in h.items():
        if event not in events:
            print(f"  FAIL {hj}: event {event} is not in hook-contract/events.json"); bad += 1
        for g in groups:
            for handler in g.get("hooks", []):
                if handler.get("type") != "command":
                    print(f"  WARN {hj}: {event} handler type {handler.get('type')!r} is Claude-only; pi/dsh runners skip it")
print("  ok" if not bad else f"  {bad} problem(s)")
sys.exit(1 if bad else 0)
PY

step "content modules: empty dsh patch, hooks paths, pi skills globs"
py - <<'PY2' || fail=1
# A content module is a dsh bundle discovered by the always-installed skills
# bridge (harness foundation, not a marketplace module), so its cordis.patch.yml
# must stay empty; every hooks.json command must name a file that ships with
# the module; and its pi manifest must resolve to real skill directories. All
# three failed silently before this check existed.
import glob, json, pathlib, re, sys, yaml
bad = 0
for mod in sorted(p for p in pathlib.Path("modules").iterdir() if p.is_dir()):
    pkg = json.load(open(mod / "package.json"))
    if (mod / "skills").is_dir() and not (mod / "lib").is_dir():
        if pkg.get("dsh", {}).get("bundle", {}).get("patch") != "./cordis.patch.yml":
            print(f"  FAIL {mod}: package.json must carry dsh.bundle.patch"); bad += 1
        else:
            patch = yaml.safe_load((mod / "cordis.patch.yml").read_text())
            if patch not in (None, []):
                print(f"  FAIL {mod}: cordis.patch.yml must be empty — the bridge is harness foundation now (see README)"); bad += 1
    for pattern in (pkg.get("pi") or {}).get("skills", []):
        if pattern.startswith("!"): continue
        hits = [h for h in glob.glob(str(mod / pattern)) if pathlib.Path(h, "SKILL.md").exists()]
        if not hits: print(f"  FAIL {mod}: pi.skills pattern {pattern!r} matches no skill directory"); bad += 1
    hj = mod / "hooks" / "hooks.json"
    if hj.exists():
        for groups in json.load(open(hj))["hooks"].values():
            for g in groups:
                for h in g.get("hooks", []):
                    for ref in re.findall(r"\$\{CLAUDE_PLUGIN_ROOT\}/([^\s\"']+)", h.get("command", "")):
                        if not (mod / ref).exists(): print(f"  FAIL {hj}: command references {ref} which is not in the module"); bad += 1
print("  ok" if not bad else f"  {bad} problem(s)")
sys.exit(1 if bad else 0)
PY2

step "agent files match agent-contract/fields.json"
py - <<'PY' || fail=1
# agents/*.md are Claude subagent files consumed on pi/dsh through a bridge held
# to agent-contract/. `claude plugin validate` is the only other check of their
# shape and it is skipped locally without the CLI, so this is the local gate.
import json, pathlib, re, sys, yaml
spec = json.load(open("agent-contract/fields.json"))
known = set(spec["required"]) | set(spec["optional"])
bad = 0
for md in sorted(pathlib.Path("modules").glob("*/agents/*.md")):
    t = md.read_text(); e = t.find("\n---", 4)
    fm = yaml.safe_load(t[4:e]) if t.startswith("---\n") and e != -1 else None
    if not isinstance(fm, dict):
        print(f"  FAIL {md}: no frontmatter"); bad += 1; continue
    name = md.stem
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", name):
        print(f"  FAIL {md}: filename must be kebab-case; it is the agent's identity"); bad += 1
    if "name" in fm and fm["name"] != name:
        print(f"  FAIL {md}: frontmatter name {fm['name']!r} != filename {name!r}"); bad += 1
    for key in spec["required"]:
        if not str(fm.get(key, "")).strip():
            print(f"  FAIL {md}: {key} is required"); bad += 1
    for key in fm:
        if key not in known:
            print(f"  WARN {md}: unknown frontmatter key {key!r} (carried through, ignored by every harness)")
    tools = fm.get("tools")
    if tools is not None:
        names = tools if isinstance(tools, list) else [x.strip() for x in str(tools).split(",") if x.strip()]
        for n in names:
            if n not in spec["claudeTools"] and not n.startswith("mcp__"):
                print(f"  WARN {md}: tool {n!r} is not a known Claude tool; pi/dsh drop it")
    if "model" in fm and fm["model"] not in spec["models"]:
        print(f"  WARN {md}: model {fm['model']!r} is not an alias; pi/dsh inherit the parent model unless mapped")
    if "{{" in t[e:]:
        print(f"  WARN {md}: body contains a '{{{{' pair; dsh renders it as '{{ {{'")
print("  ok" if not bad else f"  {bad} problem(s)")
sys.exit(1 if bad else 0)
PY

step "workflow scripts declare a literal meta"
uv run --script bin/lint-workflows.py || fail=1

step "claude plugin validate (marketplace + every Claude plugin module)"
if command -v claude >/dev/null; then
    claude plugin validate . >/dev/null 2>&1 && echo "  ok marketplace" || { echo "  FAIL: marketplace.json"; claude plugin validate . 2>&1 | tail -5; fail=1; }
    for m in modules/*/; do
        [ -f "$m/.claude-plugin/plugin.json" ] || continue
        claude plugin validate "$m" >/dev/null 2>&1 && echo "  ok $m" || { echo "  FAIL: $m"; claude plugin validate "$m" 2>&1 | tail -5; fail=1; }
    done
else
    if [ -n "${CI:-}" ]; then echo "  FAIL: claude CLI missing in CI"; fail=1; else echo "  skipped (claude CLI not on PATH)"; fi
fi

step "claude plugin test (every hooks module that has tests)"
if command -v claude >/dev/null; then
    for t in $(ls modules/*/hooks/*.test.ts modules/*/hooks/*.test.tsx 2>/dev/null | cut -d/ -f1,2 | sort -u); do
        if out=$(claude plugin test "$t" 2>&1); then echo "  ok $t"; else echo "  FAIL: $t"; echo "$out" | tail -40; fail=1; fi
    done
else
    echo "  skipped (claude CLI not on PATH)"
fi

step "a changed module bumped its version (against \$CHECK_BASE)"
# pi and dsh consume modules at a tag, so a change that keeps the version is
# invisible to them. CI sets CHECK_BASE=origin/main; locally it is skipped.
if [ -n "${CHECK_BASE:-}" ] && git rev-parse -q --verify "$CHECK_BASE" >/dev/null; then
    bad=0
    for m in $(git diff --name-only "$CHECK_BASE"...HEAD -- modules | awk -F/ '{print $2}' | sort -u); do
        [ -f "modules/$m/package.json" ] || continue
        old=$(git show "$CHECK_BASE:modules/$m/package.json" 2>/dev/null | python3 -c 'import json,sys;print(json.load(sys.stdin).get("version",""))' 2>/dev/null || true)
        new=$(python3 -c "import json;print(json.load(open('modules/$m/package.json'))['version'])")
        if [ -n "$old" ] && [ "$old" = "$new" ]; then echo "  FAIL modules/$m changed but version stays $new"; bad=1; fi
    done
    [ "$bad" = 0 ] && echo "  ok" || fail=1
else
    echo "  skipped (CHECK_BASE unset)"
fi

step "nothing published points at a path only this machine has"
# /home/<user>/ is a private path; /home/vscode/ is the dev-container fixture path.
# ~/.local/, $HOME/.local/ and /root/.local/ are XDG user paths, not .local mDNS hosts;
# host.docker.internal is Docker's own name for the host, not a private one.
# local-workers' decision-model URL is published on purpose (decided 2026-11-15).
# .wiki/ concepts cite dotfiles PRs as their source, so that repo's URL is fine there.
# Also catch homelab hostnames, RFC1918 IPs, and the author's homelab machine name
# (but not the @allada-homelab/ package scope or the repo name allada-homelab/agent-harness-marketplace).
if grep -rnIE \
    'davidallada-developer-setup|~/\.agents/lib|/home/[a-z]+/|[a-z0-9-]+\.(lan|home\.arpa|internal)\b|(://|@)[a-z0-9.-]*\.local\b|\.local[:/]|\b10\.[0-9]+\.[0-9]+\.[0-9]+\b|\b192\.168\.[0-9]+\.[0-9]+\b|\b172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+\b|allada-homelab\.[a-z]' \
    modules docs README.md .wiki --exclude-dir=node_modules --exclude-dir=__pycache__ --exclude=index.yaml \
    | grep -v '/home/vscode/' | grep -vE '(~|\$HOME|/root)/\.local/' | grep -v 'host\.docker\.internal' | grep -v '^modules/local-workers/[^:]*:[0-9]*:.*http://10\.69\.1\.169:8690/upstream/decision-default' \
    | grep -v '^\.wiki/[^:]*:[0-9]*:.*github\.com/davidallada/\.davidallada-developer-setup/pull/'; then
    echo "  FAIL: private or absolute path in publishable content"; fail=1
else
    echo "  ok"
fi

step "fleet pairing (advisory: what the paired dotfiles change is)"
bin/fleet-pairing.sh

step "python tests"
suites=()
compgen -G "modules/*/test/test_*.py" >/dev/null && suites+=(modules/*/test)
compgen -G "tests/test_*.py" >/dev/null && suites+=(tests)
if [ "${#suites[@]}" -gt 0 ]; then
    # Four at a time, as many as CI has cores: most of these tests wait for a git or gh they start.
    uv run --with pytest --with pytest-xdist --with pyyaml --with zstandard --with 'mcp>=2.1,<3' --python 3.12 \
        pytest -q -n 4 "${suites[@]}" || fail=1
else
    echo "  (none)"
fi

step "node tests (every module with a test script)"
if [ "$node_tests" = 1 ]; then
    if command -v pnpm >/dev/null; then
        pnpm install --frozen-lockfile --silent >/dev/null || pnpm install --silent >/dev/null || { echo "  FAIL: pnpm install"; fail=1; }
        pnpm -r --if-present test || fail=1
        step "conformance: every dsh plugin applies under a strict ctx, every pi extension loads"
        node --test tests/conformance/*.test.mjs 2>&1 | grep -E 'ℹ (pass|fail)|✖' || true
        node --test tests/conformance/*.test.mjs >/dev/null 2>&1 || fail=1
    else
        echo "  FAIL: pnpm not found (pass --no-node to skip locally; CI never skips)"; fail=1
    fi
else
    echo "  skipped (--no-node)"
fi

printf '\n%s\n' "$([ "$fail" -eq 0 ] && echo 'ALL CHECKS PASSED' || echo 'CHECKS FAILED')"
exit "$fail"
