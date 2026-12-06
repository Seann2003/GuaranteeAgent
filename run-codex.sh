#!/usr/bin/env bash
# Run from a dedicated, isolated development project with no production credentials.
set -euo pipefail
cd -- "$(dirname -- "$0")"
PROJECT_ROOT="$(pwd -P)"
MAX_ITERATIONS="${1:-30}"
TOKEN_BUDGET="${AGN_TOKEN_BUDGET:-1500000}"
[[ "$MAX_ITERATIONS" =~ ^[1-9][0-9]*$ ]] || { echo 'Provide a positive iteration limit.' >&2; exit 2; }
[[ "$TOKEN_BUDGET" =~ ^(0|[1-9][0-9]*)$ ]] || { echo 'AGN_TOKEN_BUDGET must be a nonnegative integer.' >&2; exit 2; }
for cmd in codex git bash; do
  command -v "$cmd" >/dev/null || { echo "Missing prerequisite: $cmd" >&2; exit 2; }
done
if command -v python3 >/dev/null && python3 --version >/dev/null 2>&1; then PYTHON_BIN=python3
elif command -v python >/dev/null && python --version >/dev/null 2>&1; then PYTHON_BIN=python
else echo 'Missing Python 3.' >&2; exit 2; fi
if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  git init -q
fi
[[ "$(cd -- "$(git rev-parse --show-toplevel)" && pwd -P)" == "$PROJECT_ROOT" ]] || {
  echo 'Run in a dedicated repository root, not a subdirectory of another Git repository.' >&2; exit 2;
}
mkdir -p .agn/logs
if ! mkdir .agn/run.lock 2>/dev/null; then
  echo 'A build is already running, or a prior run left .agn/run.lock. Check that it is inactive before removing the empty lock directory.' >&2
  exit 2
fi
GUARD_DIR="$(mktemp -d)"
finish() {
  rm -f -- "$GUARD_DIR/guard.py" "$GUARD_DIR/base.json" "$GUARD_DIR/gate.json"
  rmdir -- "$GUARD_DIR" 2>/dev/null || true
  rmdir .agn/run.lock 2>/dev/null || true
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
cp .agn/guard.py "$GUARD_DIR/guard.py"
STAMP="$(date +%Y%m%d-%H%M%S)-$$"

die() {
  echo "STOPPED: $*" >&2
  echo 'See .agn/logs and .agn/BLOCKED.md (if present). Nothing is marked complete.' >&2
  exit 1
}
check_blocked() {
  [[ ! -f .agn/BLOCKED.md ]] || die 'A genuine blocker was recorded. Resolve it, review the note, remove the blocker file, then rerun.'
}
freeze_or_load() {
  local kind="$1" permanent=".agn/$1-manifest.json" temporary="$GUARD_DIR/$1.json"
  if [[ -f "$permanent" ]]; then
    cp "$permanent" "$temporary"
  else
    "$PYTHON_BIN" "$GUARD_DIR/guard.py" freeze "$kind" "$temporary" || die "Cannot freeze $kind"
    cp "$temporary" "$permanent"
  fi
  "$PYTHON_BIN" "$GUARD_DIR/guard.py" check "$kind" "$temporary" || die "Protected $kind files differ"
}
guard_check() {
  local kind
  for kind in base gate; do
    if [[ -f "$GUARD_DIR/$kind.json" ]]; then
      cmp -s "$GUARD_DIR/$kind.json" ".agn/$kind-manifest.json" || die "Protected $kind manifest was modified"
      "$PYTHON_BIN" "$GUARD_DIR/guard.py" check "$kind" "$GUARD_DIR/$kind.json" || die "Protected $kind files were modified"
    fi
  done
}
check_budget() {
  local used
  used="$("$PYTHON_BIN" .agn/route.py usage)" || die 'Cannot calculate recorded token usage'
  if [[ "$TOKEN_BUDGET" != 0 ]] && (( used >= TOKEN_BUDGET )); then
    die "Recorded token budget reached ($used / $TOKEN_BUDGET). Increase AGN_TOKEN_BUDGET explicitly to resume."
  fi
}
record_usage() {
  local jsonlog="$1"
  "$PYTHON_BIN" .agn/route.py check-turn "$jsonlog" || die "No usage event in $jsonlog; check Codex compatibility."
  "$PYTHON_BIN" .agn/route.py usage >/dev/null || die 'Cannot record usage'
}
run_builder() {
  local prompt="$1" name="$2" model="$3" effort="$4" target="${5:-setup}"
  guard_check
  check_blocked
  check_budget
  echo "Model: $model ($effort), task: $target"
  # Bounded workspace permissions; no permission or sandbox bypass flags.
  { printf 'Runner-selected primary task: %s. Complete only this focused slice and directly related fixes. Read relevant spec sections and recent evidence, not entire historical logs.\n\n' "$target"; cat "$prompt"; } |
    codex exec --sandbox workspace-write --model "$model" -c "model_reasoning_effort=\"$effort\"" --json - > ".agn/logs/$STAMP-$name.jsonl" 2> ".agn/logs/$STAMP-$name.log" || die "Codex exited unsuccessfully ($name)"
  guard_check
  record_usage ".agn/logs/$STAMP-$name.jsonl"
  check_blocked
}
run_reviewer() {
  local prompt="$1" name="$2" model="$3" effort="$4"
  guard_check
  check_budget
  # Structured final answer from an independent, read-only invocation.
  codex exec --sandbox read-only --model "$model" -c "model_reasoning_effort=\"$effort\"" --json --output-schema .agn/review-schema.json \
    -o .agn/latest-review.json - < "$prompt" > ".agn/logs/$STAMP-$name.jsonl" 2> ".agn/logs/$STAMP-$name.log" || die "Reviewer exited unsuccessfully ($name)"
  guard_check
  record_usage ".agn/logs/$STAMP-$name.jsonl"
  check_blocked
  local state
  state="$("$PYTHON_BIN" -c 'import json; d=json.load(open(".agn/latest-review.json")); assert set(d)=={"status","summary","findings"} and d["status"] in {"PASS","FAIL","BLOCKED"} and isinstance(d["summary"],str) and isinstance(d["findings"],list) and all(isinstance(x,str) for x in d["findings"]); print(d["status"] if not (d["status"]=="PASS" and d["findings"]) else "FAIL")')" || die 'Reviewer response is invalid'
  case "$state" in
    PASS) return 0 ;;
    FAIL) return 1 ;;
    BLOCKED) die 'Independent reviewer recorded an external blocker; see .agn/latest-review.json' ;;
    *) die 'Unknown reviewer status' ;;
  esac
}
run_gate() {
  local name="$1" logfile=".agn/logs/$STAMP-$1.log"
  guard_check
  if bash scripts/verify.sh > "$logfile" 2>&1; then
    cp "$logfile" .agn/latest-verification.log
    guard_check
    return 0
  fi
  cp "$logfile" .agn/latest-verification.log
  guard_check
  return 1
}

check_blocked
freeze_or_load base
"$PYTHON_BIN" .agn/publish.py --check-remote || die 'GitHub origin verification failed'
STANDARD_MODEL="$("$PYTHON_BIN" .agn/route.py model standard)"
STRONG_MODEL="$("$PYTHON_BIN" .agn/route.py model strong)"
if [[ -f .agn/gate-manifest.json ]]; then
  freeze_or_load gate
else
  echo 'Creating the project harness and independent acceptance tests...'
  APPROVED=0
  for ((setup=1; setup<=3; setup++)); do
    run_builder .agn/prompts/BOOTSTRAP.md "setup-$setup" "$STANDARD_MODEL" medium setup
    if [[ ! -s TASKS.json || ! -s PROGRESS.md || ! -s scripts/verify.sh || ! -d tests/acceptance ]]; then
      printf '%s\n' '{"status":"FAIL","summary":"Harness files are missing","findings":["Create all required harness files and acceptance tests."]}' > .agn/latest-review.json
      continue
    fi
    if run_reviewer .agn/prompts/REVIEW_BOOTSTRAP.md "setup-review-$setup" "$STANDARD_MODEL" high; then
      APPROVED=1
      break
    fi
  done
  [[ "$APPROVED" == 1 ]] || die 'Acceptance harness failed three independent review attempts'
  freeze_or_load gate
fi

finish_success() {
  printf 'Verified and published local MVP at %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > .agn/COMPLETE
  echo 'COMPLETE: verification, independent review, and GitHub push passed.'
  echo 'https://github.com/Seann2003/GuaranteeAgent/tree/agn-build'
  echo 'Read .agn/COMPLETION.md and .agn/usage.json for evidence and recorded usage.'
  if command -v osascript >/dev/null; then
    osascript -e 'display notification "Verified and pushed to GitHub." with title "AGN build complete"' >/dev/null 2>&1 || true
  elif command -v notify-send >/dev/null; then
    notify-send 'AGN build complete' 'Verified and pushed to GitHub.' >/dev/null 2>&1 || true
  fi
  printf '\a'
  exit 0
}

if [[ -f .agn/PUBLISH_PENDING ]]; then
  echo 'Retrying publication of the previously verified commit without another model call.'
  run_gate publish-retry-verify || die 'Reverification of pending commit failed'
  "$PYTHON_BIN" .agn/publish.py --resume || die 'GitHub publication still pending'
  finish_success
fi

# Ignore a stale completion receipt: every new launch must reverify the app.
if [[ -f .agn/COMPLETE ]]; then rm -- .agn/COMPLETE; fi
for ((iteration=1; iteration<=MAX_ITERATIONS; iteration++)); do
  echo "Implementation iteration $iteration/$MAX_ITERATIONS (details in .agn/logs)"
  route="$("$PYTHON_BIN" .agn/route.py route)" || die 'Cannot select next task'
  IFS=$'\t' read -r MODEL EFFORT TARGET ATTEMPTS <<< "$route"
  run_builder .agn/prompts/BUILD.md "build-$iteration" "$MODEL" "$EFFORT" "$TARGET"
  if ! run_gate "verify-$iteration"; then
    continue
  fi
  if [[ ! -s .agn/COMPLETION.md ]]; then
    printf '%s\n' '{"status":"FAIL","summary":"Completion report missing","findings":["Produce the acceptance evidence report before handoff."]}' > .agn/latest-review.json
    continue
  fi
  if ! run_reviewer .agn/prompts/REVIEW_FINAL.md "final-review-$iteration" "$STRONG_MODEL" high; then
    continue
  fi
  if ! run_gate "final-verify-$iteration"; then
    continue
  fi
  check_blocked
  "$PYTHON_BIN" .agn/publish.py || die 'Local MVP is verified, but GitHub publication failed. Resolve the Git issue and rerun.'
  finish_success
done
die "Reached the $MAX_ITERATIONS iteration limit; the product is not verified complete. Rerun to resume."
