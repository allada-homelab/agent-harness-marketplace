#!/usr/bin/env bash
# `dual_review.sh prepare` must describe the PR as it is, or stop.
#
# Real git on a throwaway origin; `gh`, `claude`, `codex` and `sleep` are stubs on
# PATH. The PR is number 7: branch `feature` with one commit, off a `main` that has
# moved on since. Each case is a run that went wrong: GitHub refused the comments and
# the review said there were none, a failed base fetch put foreign files in scope, a
# title with `&` or a branch named `x$(cmd)` broke the run files.
set -uo pipefail
unset DUAL_REVIEW_PEER

cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
SCRIPT="$PWD/skills/dual-agent-pr-review/scripts/dual_review.sh"
SANDBOX="$(cd "$(mktemp -d)" && pwd -P)"
trap 'rm -rf "$SANDBOX"' EXIT

PASS=0; FAIL=0
pass() { PASS=$((PASS + 1)); printf "  PASS: %s\n" "$1"; }
fail() { FAIL=$((FAIL + 1)); printf "  FAIL: %s\n" "$1"; [[ -z "${2:-}" ]] || printf "       %s\n" "$2"; }
check() { local name="$1" want="$2" got="$3"; [[ "$got" == *"$want"* ]] && pass "$name" || fail "$name" "want *$want*, got: $got"; }
refuse() { local name="$1" not="$2" got="$3"; [[ "$got" != *"$not"* ]] && pass "$name" || fail "$name" "unwanted *$not* in: $got"; }

echo "── dual_review.sh prepare ──"

# The user's git config must not reach the reviewers' diff.
export HOME="$SANDBOX/home" GIT_CONFIG_NOSYSTEM=1; mkdir -p "$HOME"
unset XDG_CONFIG_HOME
git config --global user.email t@example.test; git config --global user.name t
git config --global init.defaultBranch main; git config --global diff.noprefix true
git config --global diff.interHunkContext 50

ORIGIN="$SANDBOX/origin" WORK="$SANDBOX/a-branch-name"
git init -q "$ORIGIN"
commit() { git -C "$ORIGIN" add -A && git -C "$ORIGIN" commit -qm "$1" && git -C "$ORIGIN" rev-parse HEAD; }
seq 20 > "$ORIGIN/app.txt"; FORK=$(commit base)
git -C "$ORIGIN" checkout -qb feature; { echo first; seq 2 20; echo x; } > "$ORIGIN/app.txt"; echo n > "$ORIGIN/my file.txt"; HEAD_OID=$(commit work)
git -C "$ORIGIN" update-ref refs/pull/7/head "$HEAD_OID"
git -C "$ORIGIN" checkout -q main; echo z > "$ORIGIN/foreign.txt"; BASE_OID=$(commit "moved on")
git clone -q "$ORIGIN" "$WORK"

BIN="$SANDBOX/bin"; mkdir -p "$BIN"
cat > "$BIN/gh" <<'STUB'
#!/usr/bin/env bash
case "$1 $2" in
  "pr view") cat "$GH_DIR/pr.json" ;;
  "pr diff") cat "$GH_DIR/pr.diff" ;;
  "pr list") echo '[]' ;;
  "repo view") [[ -z "${GH_NO_REPO:-}" ]] || exit 1; echo main ;;
  "api graphql")
    echo x >> "$GH_DIR/graphql.calls"
    if [[ $(wc -l < "$GH_DIR/graphql.calls") -le ${GH_REFUSALS:-0} ]]; then echo "gh: API rate limit already exceeded" >&2; exit 1; fi
    echo '{"data":{"repository":{"pullRequest":{"reviewThreads":{"nodes":[]},"reviews":{"nodes":[]},"comments":{"nodes":[
      {"author":{"login":"ann"},"body":"please rename","url":"u","createdAt":"2026-01-01"}]}}}}}' ;;
  "api repos/"*) # what `gh api … --jq <expr>` prints, or the raw answer without --jq
    if [[ "${3:-}" == --jq ]]; then jq -r "$4" "$GH_DIR/pulls.json"; else cat "$GH_DIR/pulls.json"; fi ;;
esac
STUB
printf '#!/usr/bin/env bash\nexit 0\n' | tee "$BIN/claude" > "$BIN/codex"
printf '#!/usr/bin/env bash\necho "$1" >> "$GH_DIR/sleeps"\n' > "$BIN/sleep"
chmod +x "$BIN"/*
export PATH="$BIN:$PATH" CODEX_BIN="$BIN/codex" GH_DIR="$SANDBOX/gh"
mkdir -p "$GH_DIR"; echo '[]' > "$GH_DIR/pulls.json"
git -C "$ORIGIN" diff "$FORK" "$HEAD_OID" > "$GH_DIR/pr.diff"

# pr_json [key value]...: PR 7, with fields replaced (values are JSON).
pr_json() {
  jq -n --arg h "$HEAD_OID" --arg b "$BASE_OID" '{number: 7, title: "Add x", url: "https://example.test/acme/shop/pull/7",
    author: {login: "ann"}, baseRefName: "main", baseRefOid: $b, headRefName: "feature", headRefOid: $h, body: "",
    additions: 2, deletions: 0, changedFiles: 2, files: [{path: "app.txt"}, {path: "my file.txt"}], isCrossRepository: false}' > "$GH_DIR/pr.json"
  while [[ $# -gt 0 ]]; do
    jq --arg k "$1" --argjson v "$2" '.[$k] = $v' "$GH_DIR/pr.json" > "$GH_DIR/new" && mv "$GH_DIR/new" "$GH_DIR/pr.json"; shift 2
  done
}
# prepare <n> [flags]: sets RD (the run dir), rc and ERR (stderr).
prepare() {
  local n="$1"; shift
  rm -f "$GH_DIR/graphql.calls"
  RD=$(cd "$WORK" && DUAL_REVIEW_RUNS="$SANDBOX/runs$n" DUAL_REVIEW_WORKTREES="$SANDBOX/wt" \
    "$BASH" "$SCRIPT" prepare --pr https://example.test/acme/shop/pull/7 "$@" 2>"$SANDBOX/err"); rc=$?
  ERR=$(cat "$SANDBOX/err")
}

pr_json; prepare 1
[[ $rc -eq 0 ]] && pass "a plain PR prepares" || fail "a plain PR prepares" "rc=$rc: $ERR"
check "the merge base is where the branch left main" "MERGE_BASE=$FORK" "$(cat "$RD/config.env")"
check "the comments are read" "please rename" "$(cat "$RD/comments.md")"
check "the diff has GitHub's a/ and b/ prefixes, whatever the user's config" "diff --git a/app.txt b/app.txt" "$(cat "$RD/diff.patch")"
check "nor does it join two hunks" "3" "$(grep -c '^@@' "$RD/diff.patch")"
"$BASH" "$SCRIPT" anchors "$RD" "my file.txt" 1 && pass "a new file with a space in its name is anchorable" || fail "a new file with a space in its name is anchorable"
check "the run folder is named after the PR's repository, not the checkout" "/shop-pr7-" "$RD"
check "so is the worktree" "/shop/pr-7-review" "$(grep '^WORKTREE=' "$RD/config.env")"
[[ ! -e "$RD/diff_scope_mismatch.txt" ]] && pass "no scope mismatch" || fail "no scope mismatch" "$(cat "$RD/diff_scope_mismatch.txt")"

GH_REFUSALS=1 prepare 2
check "a comment fetch GitHub refuses once is tried again" "please rename" "$(cat "$RD/comments.md")"
GH_REFUSALS=9 prepare 3
[[ $rc -eq 0 ]] && pass "refused comments do not stop the review" || fail "refused comments do not stop the review" "rc=$rc: $ERR"
refuse "refused comments are not reported as none" "No existing comments" "$(cat "$RD/comments.md" "$RD/comments.live.md")"
check "the run says the comments were not read, with GitHub's answer" "rate limit already exceeded" "$(cat "$RD/comments.md")"
check "prepare warns about it" "COMMENTS NOT READ" "$ERR"
rm -f "$GH_DIR/graphql.calls"; "$BASH" "$SCRIPT" comments "$RD" >/dev/null 2>&1
check "the comments command reads them later" "please rename" "$(cat "$RD/comments.md")"
rm -f "$GH_DIR/graphql.calls"; out=$(GH_REFUSALS=9 "$BASH" "$SCRIPT" comments "$RD" 2>&1); rc=$?
[[ $rc -ne 0 && "$out" == *"COMMENTS NOT READ"* ]] && pass "a refused re-read says so" || fail "a refused re-read says so" "rc=$rc: $out"
check "and keeps the comments read before" "please rename" "$(cat "$RD/comments.md" "$RD/comments.json")"

# The base branch cannot be fetched. Its commit is on this machine: same merge base.
git -C "$ORIGIN" config uploadpack.hideRefs refs/heads/main
prepare 4
check "an unfetchable base branch keeps the true merge base" "MERGE_BASE=$FORK" "$(cat "$RD/config.env" 2>/dev/null)"
refuse "no foreign file enters the scope" "foreign.txt" "$(cat "$RD/changed_files.txt" 2>/dev/null)"
pr_json baseRefOid '"0123456789012345678901234567890123456789"'; prepare 5
[[ $rc -ne 0 ]] && pass "an unknown base stops prepare" || fail "an unknown base stops prepare" "rc=0"
check "with git's own error" "refs/heads/main" "$ERR"
[[ -z "$(ls "$SANDBOX/runs5" 2>/dev/null)" ]] && pass "and leaves no run folder" || fail "and leaves no run folder"
git -C "$ORIGIN" config --unset uploadpack.hideRefs

# Merged with a merge commit: main now holds the head, so main gives no scope.
git -C "$ORIGIN" merge -q --no-ff -m merge feature
pr_json; prepare 6
check "a merged PR keeps its own scope" "MERGE_BASE=$FORK" "$(cat "$RD/config.env" 2>/dev/null)"
git -C "$ORIGIN" reset -q --hard "$BASE_OID"

pr_json title '"R&D: show {{USER_NAME}} \\1"'; prepare 7 --task "check A&B {{TASK}}"
check "a title with & and {{NAME}} reaches the brief unchanged" 'Title: R&D: show {{USER_NAME}} \1' "$(cat "$RD/round1/claude.prompt.md")"
check "so does the task" 'check A&B {{TASK}}' "$(cat "$RD/round1/claude.prompt.md")"
check "each brief has its own id prefix" "prefix **CX-**" "$(cat "$RD/round1/codex.prompt.md")"
out=$("$BASH" "$SCRIPT" run "$RD" round1 findings 2>&1); refuse "and the round starts" "unfilled placeholders" "$out"

BAD='b$(touch${IFS}pwned)'
git -C "$ORIGIN" branch "$BAD" "$FORK"
mkdir -p "$SANDBOX/cwd"
pr_json baseRefName "$(jq -n --arg b "$BAD" '$b')"; prepare 8
(cd "$SANDBOX/cwd" && "$BASH" "$SCRIPT" status "$RD" round1 >/dev/null 2>&1)
[[ ! -e "$SANDBOX/cwd/pwned" ]] && pass "a branch name with \$(…) never runs" || fail "a branch name with \$(…) never runs"
prepare "8 with space"; "$BASH" "$SCRIPT" status "$RD" round1 > "$SANDBOX/status.out" 2>&1; rc=$?
[[ $rc -eq 0 ]] && pass "a run folder with a space in its path works" || fail "a run folder with a space in its path works" "$(cat "$SANDBOX/status.out")"
check "PEER stays a plain line, which other tools read" $'\nPEER=codex\n' "$(cat "$RD/config.env")"
check "a base that is not the default branch is stacked" "STACKED=yes" "$(cat "$RD/config.env")"

pr_json; GH_NO_REPO=1 prepare 9
check "an unknown default branch is not called stacked" "stacked=unknown" "$ERR"
check "and the run file says the same" "STACKED=unknown" "$(cat "$RD/config.env")"

# A child PR merged into this PR's branch is this PR's own work; #9 went into main.
pull() { printf '{"number":%s,"title":"%s","state":"closed","merged_at":"2026-01-01","base":{"ref":"%s"}}' "$@"; }
echo "[$(pull 8 child feature)]" > "$GH_DIR/pulls.json"; prepare 10
refuse "a PR merged into this branch is not hidden stacking" "hidden stacking" "$ERR"
echo "[$(pull 8 child feature),$(pull 9 parent main)]" > "$GH_DIR/pulls.json"; prepare 11
check "a PR merged into the base still is" "hidden stacking" "$ERR"
refuse "and only that one is listed" "#8" "$(cat "$RD/related_prs.md")"
pr_json isCrossRepository true headRefName '"main"'; echo "[$(pull 9 parent main)]" > "$GH_DIR/pulls.json"; prepare 12
check "a fork's branch name filters nothing here" "#9" "$(cat "$RD/related_prs.md")"
echo '[]' > "$GH_DIR/pulls.json"

# 101 files: GitHub's list stops at 100, and it refuses to print a very large diff.
git -C "$ORIGIN" checkout -q feature; for i in $(seq 101); do echo "$i" > "$ORIGIN/f$i.txt"; done
HEAD_OID=$(commit big); git -C "$ORIGIN" update-ref refs/pull/7/head "$HEAD_OID"; : > "$GH_DIR/pr.diff"
pr_json changedFiles 103 files "$(jq -n '[{path: "app.txt"}, {path: "my file.txt"}] + [range(1; 99) | {path: "f\(.).txt"}]')"; prepare 13
[[ $rc -eq 0 ]] && pass "a diff GitHub does not print still prepares" || fail "a diff GitHub does not print still prepares" "$ERR"
check "every changed file is listed, past GitHub's 100" "103" "$(wc -l < "$RD/changed_files.txt" 2>/dev/null)"
[[ -d "$RD" && ! -e "$RD/diff_scope_mismatch.txt" ]] && pass "and that is no scope mismatch" || fail "and that is no scope mismatch"
pr_json changedFiles 104; prepare 14
check "a count that differs from GitHub's is a scope mismatch" "disagree" "$ERR"

echo "Results: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
