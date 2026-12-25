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
unset GIT_CONFIG_GLOBAL  # `git config --global` would write to the file it names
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
  "pr checks") cat "$GH_DIR/checks.json" 2>/dev/null || { echo "no checks reported" >&2; exit 1; }; exit 8 ;; # as gh does when one fails
  "run view") [[ "$*" == *"--job 42 --log-failed"* ]] || exit 1
    for i in $(seq 100); do printf 'unit\tstep\t2026-01-01T00:00:00Z line %s%s\n' "$i" "$([[ $i != 30 ]] || echo ' FAIL: it broke')"; done ;;
  "pr list") echo '[]' ;;
  "repo view") [[ -z "${GH_NO_REPO:-}" ]] || exit 1; echo main ;;
  "api graphql")
    echo x >> "$GH_DIR/graphql.calls"
    if [[ $(wc -l < "$GH_DIR/graphql.calls") -le ${GH_REFUSALS:-0} ]]; then echo "gh: API rate limit already exceeded" >&2; exit 1; fi
    echo '{"data":{"repository":{"pullRequest":{"reviewThreads":{"nodes":[]},"reviews":{"nodes":[
      {"author":{"login":"helper","__typename":"Bot"},"state":"COMMENTED","body":"0 findings <!-- app.py -->","url":"u","createdAt":"2026-01-01"}]},"comments":{"nodes":[
      {"author":{"login":"ann","__typename":"User"},"body":"please rename","url":"u","createdAt":"2026-01-01"},
      {"author":{"login":"cov","__typename":"Bot"},"body":"Patch coverage: 94.07%","url":"u","createdAt":"2026-01-02"},
      {"author":{"login":"helper","__typename":"Bot"},"body":"`src/app.py` drops the lock","url":"u","createdAt":"2026-01-03"}]}}}}}' ;;
  "api repos/"*) # what `gh api … --jq <expr>` prints, or the raw answer without --jq
    if [[ "${3:-}" == --jq ]]; then jq -r "$4" "$GH_DIR/pulls.json"; else cat "$GH_DIR/pulls.json"; fi ;;
esac
STUB
printf '#!/usr/bin/env bash\nexit 0\n' | tee "$BIN/claude" > "$BIN/agy"
# codex: `app-server` answers the limits question like codex 0.169.0, from CODEX_USED
# ("<5-hour %> <week %> <ordinaryUsageAllowed>"), and ends when its stdin closes. Without
# CODEX_USED it knows no such command.
cat > "$BIN/codex" <<'STUB'
#!/usr/bin/env bash
[[ "$1" != login || -z "${CODEX_LOGGED_OUT:-}" ]] || exit 1
[[ "$1" == app-server ]] || exit 0
echo x >> "$GH_DIR/limit.reads"
[[ -z "${CODEX_HANGS:-}" ]] || exec /bin/sleep 30
[[ -n "${CODEX_USED:-}" ]] || exit 2
read -r hours week allowed <<<"$CODEX_USED"
read -r init; read -r _; read -r ask
[[ "$init" == *'"initialize"'* && "$ask" == *'"account/rateLimits/read"'* ]] || exit 3
echo '{"id":1,"result":{}}'
printf '{"id":2,"result":{"ordinaryUsageAllowed":%s,"rateLimits":{"primary":{"usedPercent":%s,"windowDurationMins":300,"resetsAt":1798076733},"secondary":{"usedPercent":%s,"windowDurationMins":10080,"resetsAt":1798327647}}}}\n' "$allowed" "$hours" "$week"
cat >/dev/null
STUB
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
  RD=$(cd "$WORK" && DUAL_REVIEW_RUNS="$SANDBOX/runs$n" DUAL_REVIEW_WORKTREES="$SANDBOX/wt$n" \
    "$BASH" "$SCRIPT" prepare --pr https://example.test/acme/shop/pull/7 "$@" 2>"$SANDBOX/err"); rc=$?
  ERR=$(cat "$SANDBOX/err")
}

pr_json; prepare 1
[[ $rc -eq 0 ]] && pass "a plain PR prepares" || fail "a plain PR prepares" "rc=$rc: $ERR"
check "the merge base is where the branch left main" "MERGE_BASE=$FORK" "$(cat "$RD/config.env")"
check "the comments are read" "please rename" "$(cat "$RD/comments.md")"
check "a bot's claim about a file too" "drops the lock" "$(cat "$RD/comments.live.md")"
check "but not what a status bot posts" "2 total, 2 unresolved" "$ERR"
check "a PR without checks prepares, and says so" "checks could not be read, or it has none" "$(cat "$RD/checks.md")"
refuse "a small change raises no extra question" "Questions this diff raises" "$(cat "$RD/round1/claude.prompt.md")"
check "the diff has GitHub's a/ and b/ prefixes, whatever the user's config" "diff --git a/app.txt b/app.txt" "$(cat "$RD/diff.patch")"
check "nor does it join two hunks" "3" "$(grep -c '^@@' "$RD/diff.patch")"
"$BASH" "$SCRIPT" anchors "$RD" "my file.txt" 1 && pass "a new file with a space in its name is anchorable" || fail "a new file with a space in its name is anchorable"
check "the run folder is named after the PR's repository, not the checkout" "/shop-pr7-" "$RD"
check "so is the worktree" "/shop/pr-7-${RD: -15}-review" "$(grep '^WORKTREE=' "$RD/config.env")"
[[ ! -e "$RD/diff_scope_mismatch.txt" ]] && pass "no scope mismatch" || fail "no scope mismatch" "$(cat "$RD/diff_scope_mismatch.txt")"

GH_REFUSALS=1 prepare 2
check "a comment fetch GitHub refuses once is tried again" "please rename" "$(cat "$RD/comments.md")"
GH_REFUSALS=9 prepare 3
[[ $rc -eq 0 ]] && pass "refused comments do not stop the review" || fail "refused comments do not stop the review" "rc=$rc: $ERR"
refuse "refused comments are not reported as none" "No existing comments" "$(cat "$RD/comments.md" "$RD/comments.live.md")"
check "the run says the comments were not read, with GitHub's answer" "rate limit already exceeded" "$(cat "$RD/comments.md")"
check "prepare warns about it" "COMMENTS NOT READ" "$ERR"
check "and names the command that asks again" "\`dual-review next $RD\` asks again" "$(cat "$RD/comments.md")"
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
check "each brief has its own id prefix" "prefix **SN-**" "$(cat "$RD/round1/sonnet.prompt.md")"
out=$("$BASH" "$SCRIPT" run "$RD" round1 findings 2>&1); refuse "and the round starts" "unfilled placeholders" "$out"

BAD='b$(touch${IFS}pwned)'
git -C "$ORIGIN" branch "$BAD" "$FORK"
mkdir -p "$SANDBOX/cwd"
pr_json baseRefName "$(jq -n --arg b "$BAD" '$b')"; prepare 8
(cd "$SANDBOX/cwd" && "$BASH" "$SCRIPT" status "$RD" round1 >/dev/null 2>&1)
[[ ! -e "$SANDBOX/cwd/pwned" ]] && pass "a branch name with \$(…) never runs" || fail "a branch name with \$(…) never runs"
prepare "8 with space"; "$BASH" "$SCRIPT" status "$RD" round1 > "$SANDBOX/status.out" 2>&1; rc=$?
[[ $rc -eq 0 ]] && pass "a run folder with a space in its path works" || fail "a run folder with a space in its path works" "$(cat "$SANDBOX/status.out")"
check "PEER stays a plain line, which other tools read" $'\nPEER=sonnet\n' "$(cat "$RD/config.env")"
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

# What the reviewers cannot look up: checks, installed libraries, and this diff's questions.
printf 'import foo\n@app.get("/x")\n' > "$ORIGIN/api.py"; HEAD_OID=$(commit api); git -C "$ORIGIN" update-ref refs/pull/7/head "$HEAD_OID"
SITE="$WORK/.venv/lib/python3.12/site-packages"; mkdir -p "$SITE/foo-1.2.dist-info"; echo "foo/__init__.py,," > "$SITE/foo-1.2.dist-info/RECORD"
jq -n '[{name: "unit", bucket: "fail", link: "https://github.com/acme/shop/actions/runs/1/job/42"},
  {name: "build", bucket: "fail", link: "https://ci.example.test/1"}, {name: "lint", bucket: "pass", link: "u"}, {name: "e2e", bucket: "pending", link: "u"}]' > "$GH_DIR/checks.json"
pr_json changedFiles 104; prepare 15 --context-repo "$ORIGIN"
check "prepare counts the failing checks" "2 of 4 checks fail, 1 still run" "$ERR"
check "a failing check carries the lines about the failure, wherever they are" $'```\nline 30 FAIL: it broke\nline 31\nline 32\n[…]' "$(cat "$RD/checks.md")"
check "and the end of its log" $'line 99\nline 100\n```' "$(cat "$RD/checks.md")"
refuse "and no more than that" "line 50" "$(cat "$RD/checks.md")"
check "one without a log is named with its link" $'## build\nhttps://ci.example.test/1' "$(cat "$RD/checks.md")"
refuse "a passing one is not listed" "lint" "$(cat "$RD/checks.md")"
check "an installed library is listed with its version" "foo 1.2" "$(cat "$RD/libraries.md")"
check "and the reviewers may read its source, beside the user's context repos" "$SITE"$'\n'"$ORIGIN" "$(cat "$RD/context_repos.txt")"
for who in claude sonnet; do check "$who is asked what this diff raises" "Which guard runs before it" "$(cat "$RD/round1/$who.prompt.md")"; done
rm "$GH_DIR/checks.json"

# ── who the second reviewer is ──
# peer <n> <changed lines> [prepare flags]: prints "<peer> <model>/<effort> — <why>".
peer() {
  local n="$1" lines="$2"; shift 2
  rm -f "$GH_DIR/limit.reads"
  pr_json changedFiles 103 additions "$((lines - 1))" deletions 1
  prepare "$n" "$@"
  # shellcheck disable=SC1091
  (PEER=none; [[ $rc -ne 0 ]] || source "$RD/config.env"; echo "$PEER ${PEER_MODEL:-}/${PEER_EFFORT:-} — ${PEER_WHY:-$ERR}")
}
SOL="codex gpt-6.2-sol/medium" SONNET="sonnet sonnet/high"
check "299 changed lines are read by Sonnet" "$SONNET — 299 changed lines" "$(CODEX_USED="0 0 true" peer 20 299)"
[[ ! -e "$GH_DIR/limit.reads" ]] && pass "without reading the Codex limit" || fail "without reading the Codex limit"
check "a codex that cannot run does not stop a review nobody asked it for" "$SONNET — Codex cannot run here: codex (" "$(CODEX_LOGGED_OUT=1 peer 27 300)"
# Every tool of this machine but codex.
mkdir "$SANDBOX/no-codex"; tr : '\n' <<<"$PATH" | while IFS= read -r dir; do ln -s "$dir"/* "$SANDBOX/no-codex" 2>/dev/null; done; rm "$SANDBOX/no-codex/codex"
got=$(CODEX_BIN="" PATH="$SANDBOX/no-codex" peer 19 300)
check "nor does a codex that is not installed" "$SONNET — Codex cannot run here: codex CLI not found" "$got"
refuse "and that is the only reason given" "not logged in" "$got"
check "it says how to install Codex" "Install it with: npm i -g @openai/codex, then run: codex login" "$got"
check "and what the review is worth without it" "two Claude models review, which is weaker evidence than two model families" "$got"
check "a small PR says so too" "$SONNET — Codex cannot run here: codex (" "$(CODEX_LOGGED_OUT=1 peer 30 10)"
refuse "where Codex could run, nothing is called weaker" "weaker evidence" "$(CODEX_USED="0 0 true" peer 31 10)"
check "but a codex the user named does, and the way around it is said" "login, or use --peer sonnet" "$(CODEX_LOGGED_OUT=1 peer 28 300 --peer codex)"
check "300 are read by Codex when its limit has room" "$SOL — first review of 300 changed lines; Codex limit: 5 hours 94% used, resets" "$(CODEX_USED="94 79 true" peer 21 300)"
check "a 5-hour window without room for one run means Sonnet" "$SONNET — the Codex limit has no room: 5 hours 95% used" "$(CODEX_USED="95 0 true" peer 22 300)"
check "so does a week at 80%" "week 80% used" "$(CODEX_USED="0 80 null" peer 23 300 | grep "^$SONNET")"
check "so does an account that refuses ordinary use" "$SONNET" "$(CODEX_USED="0 0 false" peer 24 300)"
check "a limit nobody can read does not stop the review: Codex, and the fallback behind it" "$SOL — first review of 300 changed lines; Codex limit: could not be read" "$(peer 25 300)"
# A `timeout` that ends the limit read after one second, whatever it is asked for.
printf '#!/usr/bin/env bash\nshift; [[ "$*" == *app-server ]] || exec "$@"\n"$@" <&0 & p=$!; /bin/sleep 1; kill $p; exit 124\n' > "$BIN/timeout"; chmod +x "$BIN/timeout"
SECONDS=0; check "nor does a limit read that hangs" "could not be read" "$(CODEX_HANGS=1 peer 26 300)"
[[ $SECONDS -lt 20 ]] && pass "and it is given up on, not waited for" || fail "and it is given up on, not waited for" "$SECONDS s"
rm "$BIN/timeout"
check "prepare says what confines the reviewer it picked" "its sandbox: " "$(cat "$SANDBOX/err")"
check "a peer the user names wins over the rule" "$SOL — named by the user" "$(CODEX_USED="99 99 false" peer 27 10 --peer codex)"
check "so does the machine's own setting" "agy gemini-4-neon-medium/ — named by the user" "$(DUAL_REVIEW_PEER=agy CODEX_USED="0 0 true" peer 28 300)"
check "a model without its peer is refused" "need --peer" "$(peer 29 300 --peer-model gpt-6.1-sol)"

# ── a PR reviewed before ──
# Run folders are named by the second, so a case that starts a run waits for a new name.
again() { /bin/sleep 1.1; prepare 40 "$@"; }
pr_json changedFiles 103 additions 400; prepare 40 --peer codex; FIRST="$RD"
again; [[ $rc -eq 0 ]] && pass "an unfinished run does not count as a review" || fail "an unfinished run does not count as a review" "$ERR"
rm -rf "$RD"; echo "CC-1 blocking: the old ledger" > "$FIRST/final.md"
again; [[ $rc -eq 3 && -z "$RD" && "$(ls "$SANDBOX/runs40")" == "${FIRST##*/}" ]] && pass "a commit with a finished review is not reviewed again" || fail "a commit with a finished review is not reviewed again" "rc=$rc RD=$RD"
check "it says so" "ALREADY REVIEWED" "$ERR"
check "and shows the old result" "CC-1 blocking: the old ledger" "$ERR"
again --force; [[ $rc -eq 0 && "$RD" != "$FIRST" ]] && pass "--force reviews it again" || fail "--force reviews it again" "rc=$rc: $ERR"
check "with the old result as the prior review" "the old ledger" "$(cat "$RD/prior.md" 2>/dev/null)"
rm -rf "$RD"
pr_json changedFiles 103 baseRefName '"other"'; git -C "$ORIGIN" branch -q other "$FORK"
again; [[ $rc -eq 0 ]] && pass "the same commit against another base is another diff" || fail "the same commit against another base is another diff" "rc=$rc: $ERR"
rm -rf "$RD"
# The base gains a line between two hunks of the PR, and the PR is rebased onto it.
git -C "$ORIGIN" checkout -q main; { seq 10; echo mid; seq 11 20; } > "$ORIGIN/app.txt"
same() { printf 'same\n%.0s' $(seq "$1"); }; same 20 > "$ORIGIN/same.txt"; commit mid >/dev/null
git -C "$ORIGIN" checkout -q -B rebased "$HEAD_OID"; git -C "$ORIGIN" rebase -q main || fail "the test's rebase" "it stopped"
HEAD_OID=$(git -C "$ORIGIN" rev-parse HEAD); git -C "$ORIGIN" update-ref refs/pull/7/head "$HEAD_OID"
pr_json changedFiles 103; again; [[ $rc -eq 3 && "$(ls "$SANDBOX/runs40")" == "${FIRST##*/}" ]] && pass "a pure rebase is not reviewed again" || fail "a pure rebase is not reviewed again" "rc=$rc: $ERR"
check "and shows the old result, saying why" "the commit is new, but the change is the one that has a finished review" "$ERR"
again --force; [[ $rc -eq 0 ]] && pass "--force reviews a rebase too" || fail "--force reviews a rebase too" "rc=$rc: $ERR"
rm -rf "$RD"
push() { HEAD_OID=$(commit push); git -C "$ORIGIN" update-ref refs/pull/7/head "$HEAD_OID"; }
# Two pushes whose diffs differ from the one before only as a rebase's do: in a blob id, and in line numbers.
printf '\0one' > "$ORIGIN/pic.bin"; { same 5; echo new; same 15; } > "$ORIGIN/same.txt"; push
pr_json changedFiles 105; again --force; echo x > "$RD/final.md"; SEEN="$RD"
printf '\0two' > "$ORIGIN/pic.bin"; push; pr_json changedFiles 105; again
[[ $rc -eq 0 ]] && pass "a push that only changes a binary file is no rebase" || fail "a push that only changes a binary file is no rebase" "$ERR"
{ same 12; echo new; same 8; } > "$ORIGIN/same.txt"; push; pr_json changedFiles 105; rm -rf "$RD"; again --force; rm -rf "$SEEN"; SEEN="$RD"; echo x > "$RD/final.md"
{ same 5; echo new; same 15; } > "$ORIGIN/same.txt"; push; pr_json changedFiles 105; again
[[ $rc -eq 0 ]] && pass "nor is one that only moves a line" || fail "nor is one that only moves a line" "$ERR"
rm -rf "$RD" "$SEEN"
echo more >> "$ORIGIN/app.txt"; push
pr_json changedFiles 103 additions 400; CODEX_USED="0 0 true" again
check "a new commit finds the earlier review by itself" "$FIRST" "$(grep '^PRIOR_RUN=' "$RD/config.env" 2>/dev/null)"
check "and a re-review is read by Sonnet, whatever its size" "PEER=sonnet" "$(cat "$RD/config.env" 2>/dev/null)"
pr_json changedFiles 103 url '"https://example.test/acme/shop/pull/70"'; prepare 41; echo x > "$RD/final.md"
pr_json changedFiles 103; /bin/sleep 1.1; prepare 41
check "PR 70's review is not PR 7's" "PRIOR_RUN=''" "$(cat "$RD/config.env" 2>/dev/null)"

echo "Results: $PASS passed, $FAIL failed"
[[ $FAIL -eq 0 ]]
