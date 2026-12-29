#!/usr/bin/env bash
# Calls the gate of the running demo (compose.yaml) with the CLI of the MCP
# Inspector image, as a person does with its page: the CLI reads the same server
# file (demo/inspector.mcp.json: the gate, the key of assistant-support and the
# _meta keys), so a value that no longer works fails here. Four steps, each with
# a time limit (INSPECTOR_STEP_LIMIT seconds, 60 by default):
#   1. tools/list gives billing_issue_credit_note and reststroke-answer;
#   2. tools/call of billing_issue_credit_note (F-2026-001, 120.00) answers
#      "pending" with a handle: the gate answers a call that waits with a tool
#      error, so the CLI exits 5, which is the expected result of this step and
#      no other exit code and no other payload is;
#   3. bob accepts the call through its decision page (demo_checks.decide);
#   4. reststroke-answer with the handle gives the result of the tool.
# A step that fails prints one line that names it, then up to five lines of the
# error, and the script exits 1. Each run sends a new origin_reference, so a
# second run on the same demo makes a second call. It runs seed_demo first, as
# demo_replay.sh does.
# The reason sent and the start of the answer are in the language of the demo
# (DEMO_LANGUAGE, read from the web service: scripts/demo_texts.sh).
# Start the demo first: docker compose up -d --wait
# Usage: scripts/demo_inspector.sh
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
# shellcheck source=scripts/demo_texts.sh
source "$root/scripts/demo_texts.sh"

step_limit="${INSPECTOR_STEP_LIMIT:-60}"
meta_prefix="io.github.tryph0n.reststroke"
errors="$(mktemp)"
trap 'rm -f "$errors"' EXIT

fail() {
  local step="$1" reason="$2"
  echo "Inspector check FAILED at step \"${step}\": ${reason}" >&2
  if [ -s "$errors" ]; then
    tail -n 5 "$errors" >&2
  fi
  exit 1
}

# Runs one command with the time limit; sets run_out and run_status.
limited() {
  run_status=0
  run_out="$(timeout --kill-after=5 "$step_limit" "$@" 2>"$errors")" || run_status=$?
}

# Runs the CLI of the Inspector image on the server file, with the gate.
cli() {
  limited docker compose run --rm --no-deps -T inspector \
    --cli --config /etc/inspector/servers.json --server gate --format json "$@"
}

not_in_time() {
  [ "$run_status" -eq 124 ] || [ "$run_status" -eq 137 ]
}

if ! command -v jq >/dev/null 2>&1; then
  echo "jq is not installed: this script needs it to read the answers of the Inspector" >&2
  exit 1
fi
if [ -z "$(docker compose ps --status running -q inspector)" ]; then
  echo "The inspector service is not running: start the demo with docker compose up -d --wait" >&2
  exit 1
fi
limited docker compose exec -T web python manage.py seed_demo --verbosity 0
[ "$run_status" -eq 0 ] || fail "seed_demo" "the demo data did not load (exit ${run_status})"

load_demo_texts || exit 1

cli --method tools/list
if not_in_time; then
  fail "tools/list" "no answer in ${step_limit} s"
fi
[ "$run_status" -eq 0 ] ||
  fail "tools/list" "the Inspector did not reach the gate, or the gate refused it (exit ${run_status})"
for tool in billing_issue_credit_note reststroke-answer; do
  jq -e --arg tool "$tool" '.result.tools | map(.name) | index($tool) != null' \
    <<<"$run_out" >/dev/null 2>&1 ||
    fail "tools/list" "the list lacks ${tool}"
done

origin="inspector-check-$(date +%s)-$$"
cli --method tools/call --tool-name billing_issue_credit_note \
  --tool-arg invoice=F-2026-001 --tool-arg amount=120.00 \
  --tool-arg "reason=${credit_reason}" \
  --metadata "${meta_prefix}/origin_reference=${origin}"
if not_in_time; then
  fail "tools/call" "no answer in ${step_limit} s"
fi
[ "$run_status" -eq 5 ] ||
  fail "tools/call" "the Inspector exited ${run_status}, not 5 (the call that waits)"
# The answer of the gate to a call that waits is a tool error that holds JSON.
pending='.result.isError == true
  and ((.result.content[0].text | fromjson) as $answer
    | $answer.answer == "pending"
      and ($answer.handle | type == "string" and length > 0))'
jq -e "$pending" <<<"$run_out" >/dev/null 2>&1 ||
  fail "tools/call" "exit 5 with another payload than pending: ${run_out}"
handle="$(jq -r '.result.content[0].text | fromjson | .handle' <<<"$run_out")"

limited docker compose exec -T web python -m demo_checks.decide accept \
  --origin-reference "$origin" --as bob@acme.example
if not_in_time; then
  fail "accept" "no answer in ${step_limit} s"
fi
[ "$run_status" -eq 0 ] ||
  fail "accept" "bob could not accept the call on its decision page (exit ${run_status})"

cli --method tools/call --tool-name reststroke-answer --tool-arg "handle=${handle}"
if not_in_time; then
  fail "reststroke-answer" "no answer in ${step_limit} s"
fi
[ "$run_status" -eq 0 ] ||
  fail "reststroke-answer" "the Inspector exited ${run_status}: ${run_out}"
jq -e --arg start "$credit_note" '.result.isError == false
  and (.result.content[0].text | startswith($start))' \
  <<<"$run_out" >/dev/null 2>&1 ||
  fail "reststroke-answer" "not the result of the tool: ${run_out}"

echo "Inspector check OK"
