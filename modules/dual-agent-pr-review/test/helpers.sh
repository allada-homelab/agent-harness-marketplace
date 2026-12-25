#!/usr/bin/env bash
# The dual_review.sh helpers that decide what a run reports, against fixtures
# shaped like real codex logs and git histories:
#   write_prior          — a re-review with no delta must not abort prepare
#                          (an assignment ending in a failed `$( … )` exits
#                          under set -e, and prepare's trap then deletes the run)
#   codex_worktree_execs — parallel exec batches log every header first, then
#                          the results with no header; one command can read both
#                          the code and the run dir
#   codex_failure_cause  — a timeout is a timeout even when the log quotes "401"
#   cmd_anchors          — GitHub rejects a whole review for one bad anchor
# The functions are EXTRACTED from the real script and run under set -euo
# pipefail, as they do there.
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
SCRIPT="$PWD/skills/dual-agent-pr-review/scripts/dual_review.sh"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT

PASS=0; FAIL=0
pass() { PASS=$((PASS + 1)); printf "  PASS: %s\n" "$1"; }
fail() { FAIL=$((FAIL + 1)); printf "  FAIL: %s\n" "$1"; [[ -z "${2:-}" ]] || printf "       %s\n" "$2"; }
check() { local name="$1" want="$2" got="$3"; [[ "$got" == *"$want"* ]] && pass "$name" || fail "$name" "want *$want*, got: $got"; }

echo "── dual_review.sh helpers ──"

FN="$SANDBOX/fn.sh"
for f in die info pr_diff write_prior out_of_time codex_failure_cause codex_worktree_execs cmd_anchors; do
  sed -n "/^$f() {/,/^}/p" "$SCRIPT" >> "$FN"
done
# Run a helper the way the script does: under set -euo pipefail, in a subshell.
run() { "$BASH" -c 'set -euo pipefail; source "$1"; shift; "$@"' _ "$FN" "$@"; }

# ── write_prior ──
REPO="$SANDBOX/repo"; git init -q "$REPO"
git -C "$REPO" -c user.email=t@t -c user.name=t commit -q --allow-empty -m one
H1=$(git -C "$REPO" rev-parse HEAD)
echo "x" > "$REPO/a.txt"; git -C "$REPO" add a.txt
git -C "$REPO" -c user.email=t@t -c user.name=t commit -q -m two
H2=$(git -C "$REPO" rev-parse HEAD)
prior_run() { local d="$SANDBOX/prior-$1"; mkdir -p "$d"; printf '{"headRefOid":"%s"}' "$2" > "$d/pr.json"; echo "# Venn" > "$d/venn.md"; echo "$d"; }
new_run() { local d="$SANDBOX/run-$1"; mkdir -p "$d"; printf 'a.txt\n' > "$d/changed_files.txt"; echo "$d"; }

RD=$(new_run same); note=$(run write_prior "$(prior_run same "$H2")" "$RD" "$REPO" "$H2" 2>/dev/null); rc=$?
[[ $rc -eq 0 ]] && pass "an unmoved head (empty delta) does not abort prepare" || fail "an unmoved head (empty delta) does not abort prepare" "rc=$rc"
check "an unmoved head is said so in the note" "has not moved" "$note"

RD=$(new_run gone); note=$(run write_prior "$(prior_run gone 0123456789abcdef0123456789abcdef01234567)" "$RD" "$REPO" "$H2" 2>/dev/null); rc=$?
[[ $rc -eq 0 ]] && pass "a prior head missing from the repo does not abort prepare" || fail "a prior head missing from the repo does not abort prepare" "rc=$rc"
check "the note still points at prior.md" "prior.md" "$note"

RD=$(new_run moved); note=$(run write_prior "$(prior_run moved "$H1")" "$RD" "$REPO" "$H2" 2>/dev/null)
check "a moved head yields a delta limited to the PR's files" "a.txt" "$(cat "$RD/delta.patch" 2>/dev/null)"
check "the note points at delta.patch" "delta.patch" "$note"
check "prior.md falls back to the prior Venn" "# Venn" "$(cat "$RD/prior.md")"

# ── codex_worktree_execs ──
RUNDIR=/runs/r1
LOG="$SANDBOX/batch.log"
cat > "$LOG" <<EOF
exec
/bin/bash -lc 'cat $RUNDIR/diff.patch' in /wt
exec
/bin/bash -lc 'sed -n 1,9p src/a.py' in /wt
exec
/bin/bash -lc 'sed -n 1,9p src/b.py' in /wt
 succeeded in 3ms:
output
 succeeded in 4ms:
output
 succeeded in 5ms:
output
exec
/bin/bash -lc 'cat $RUNDIR/pr.json' in /wt
 succeeded in 1ms:
{}
EOF
check "a parallel batch credits successes beyond its run-dir reads" "2" "$(run codex_worktree_execs "$LOG" "$RUNDIR")"
cat > "$LOG" <<EOF
exec
/bin/bash -lc 'cat $RUNDIR/diff.patch' in /wt
exec
/bin/bash -lc 'ls src' in /wt
 succeeded in 3ms:
output
 exited 1 in 2ms:
ls: src: Operation not permitted
EOF
check "a denied worktree read beside a run-dir read credits nothing" "0" "$(run codex_worktree_execs "$LOG" "$RUNDIR")"
# One command, one exit status and its output, as codex logs it.
one_exec() { printf 'exec\n/bin/zsh -lc "%s" in /wt\n %s in 0ms:\n%s\n' "$1" "$2" "$3" > "$LOG"; run codex_worktree_execs "$LOG" "$RUNDIR"; }
check "one command that reads the code and the diff is a worktree read" "1" \
  "$(one_exec "nl -ba src/a.py | sed -n 1,9p"$'\n'"rg -n foo $RUNDIR/diff.patch" succeeded "1 import os")"
check "a last search without a match does not void the reads before it" "1" \
  "$(one_exec "nl -ba src/a.py"$'\n'"rg -n foo $RUNDIR/diff.patch"$'\n'"rg -n foo src/b.py" "exited 1" "1 import os")"
check "a search without a match on its own is no read" "0" "$(one_exec "rg -n foo src/" "exited 1" "")"
check "a denied read in one command with a run-dir read credits nothing" "0" \
  "$(one_exec "sed -n 1,9p src/a.py; cat $RUNDIR/diff.patch" succeeded "sed: src/a.py: Operation not permitted"$'\n'"diff --git a/src/a.py b/src/a.py")"
check "searching the diff for a file name is no read of that file" "0" \
  "$(one_exec "cd /wt && grep -n src/a.py $RUNDIR/diff.patch 2>/dev/null" succeeded "+++ b/src/a.py")"
check "a run-dir file read by a relative path is no worktree read" "0" \
  "$(one_exec "cd $RUNDIR && cat prior.md && sed -n 1,9p related_prs.md" succeeded "earlier findings")"
check "a script that opens only a run-dir file is no worktree read" "0" \
  "$(one_exec "python3 -c 'import json"$'\n'"d = json.load(open(\\\"$RUNDIR/pr.json\\\"))"$'\n'"print(d.title)'" succeeded "Add x")"
check "what codex says after a failed command is not its output" "0" \
  "$(one_exec "ls" "exited 1" $'\ncodex\nEvery file read failed.')"
check "nor is its final answer" "0" "$(one_exec "ls" "exited 1" '{"summary":"Every file-read command failed.","findings":[]}')"

# ── codex_failure_cause ──
D="$SANDBOX/cause"; mkdir -p "$D"
printf 'exec\n/bin/bash -lc "grep 401 src/auth.py" in /wt\n succeeded in 3ms:\n12: raise HTTPError("401 Unauthorized")\n' > "$D/codex.log"
echo 124 > "$D/codex.exit"
check "a timeout is named as a timeout even when the log quotes 401, with what helps" "codex timed out after ?s — a run keeps its limit, so start the review again with a longer --timeout" "$(run codex_failure_cause "$D")"
echo 1 > "$D/codex.exit"
got=$(run codex_failure_cause "$D")
[[ -z "$got" ]] && pass "quoted code alone is not read as an auth failure" || fail "quoted code alone is not read as an auth failure" "got: $got"
echo "2026-10-12T20:25:23Z ERROR codex_api: HTTP error: 401 Unauthorized" >> "$D/codex.log"
check "codex's own 401 error line is named, with a command that is there" "not logged in (401) — run 'codex login', then \`dual-review next\`" "$(run codex_failure_cause "$D")"
S="$SANDBOX/sbx"; mkdir -p "$S"; echo 0 > "$S/codex.exit"
printf '%s\n' 'exec' "/bin/bash -lc 'ls' in /wt" ' exited 1 in 2ms:' \
  '{"summary":"Every file-read command failed: the sandbox requires bubblewrap, which is unavailable.","findings":[]}' > "$S/codex.log"
check "a sandbox failure reported only in codex's answer is named" "sandbox" "$(run codex_failure_cause "$S")"

# ── cmd_anchors ──
A="$SANDBOX/anch"; mkdir -p "$A"
cat > "$A/diff.patch" <<'EOF'
diff --git a/src/a.py b/src/a.py
--- a/src/a.py
+++ b/src/a.py
@@ -10,4 +10,6 @@ def f():
 x
+y
diff --git a/gone.py b/gone.py
--- a/gone.py
+++ /dev/null
@@ -1,3 +0,0 @@
-z
EOF
run cmd_anchors "$A" src/a.py 15 && pass "a line inside a hunk is anchorable" || fail "a line inside a hunk is anchorable"
run cmd_anchors "$A" src/a.py 16 && fail "a line past the hunk is not anchorable" || pass "a line past the hunk is not anchorable"
printf 'diff --git a/my docs/a b.md b/my docs/a b.md\n--- a/my docs/a b.md\t\n+++ b/my docs/a b.md\t\n@@ -1 +1,3 @@\n x\n+++ y\n+z\n@@ -9 +11,2 @@\n q\n+r\n' >> "$A/diff.patch"
run cmd_anchors "$A" "my docs/a b.md" 2 && pass "a path with spaces is anchorable" || fail "a path with spaces is anchorable"
run cmd_anchors "$A" "my docs/a b.md" 12 && pass "an added line that starts with ++ is not a file header" || fail "an added line that starts with ++ is not a file header"
run cmd_anchors "$A" gone.py 1 && fail "a deleted file has no head-side anchor" || pass "a deleted file has no head-side anchor"

echo "Results: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
