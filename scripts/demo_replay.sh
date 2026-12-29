#!/usr/bin/env bash
# Replays the scripted agent on the running demo (compose.yaml) and checks the
# answers of its log: with Django up (read by rule, then two calls that wait for
# a person). Then it runs the LangGraph agent assistant-reminders with its
# scripted model (the list of the late invoices, two reminders that pass, two
# that wait for a person), and last the scripted agent with web stopped (the gate
# refuses the HTTP request). web is started
# again at the end, whatever the result, and waits until it is healthy (up to
# WEB_WAIT_LIMIT seconds, 120 by default; the script then exits 1), so a second
# run can follow at once. It also waits for web to be healthy before it starts.
# It runs seed_demo first, so the budget of the rule that accepts names starts
# again.
# The log lines are in the language of the demo (DEMO_LANGUAGE, read from the
# web service: scripts/demo_texts.sh), so the same script plays both languages.
# Start the demo first: docker compose up -d --wait
# Usage: scripts/demo_replay.sh
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
# shellcheck source=scripts/demo_texts.sh
source "$root/scripts/demo_texts.sh"

gate_running() {
  [ -n "$(docker compose ps --status running -q gate)" ]
}

web_wait_limit="${WEB_WAIT_LIMIT:-120}"
web_wait_step="${WEB_WAIT_STEP:-2}"

wait_web_healthy() {
  local status
  SECONDS=0
  until status="$(docker compose ps --format '{{.Status}}' web)" &&
    [[ "$status" == *"(healthy)"* ]]; do
    if [ "$SECONDS" -ge "$web_wait_limit" ]; then
      echo "web is not healthy after ${web_wait_limit} s" >&2
      return 1
    fi
    sleep "$web_wait_step"
  done
}

restore_web() {
  docker compose start web
  wait_web_healthy || exit 1
}

# The agent always exits 0, so only the lines of its log decide. With web
# stopped, the gate refuses the HTTP request and the log holds one line, which
# starts with the refusal of the gate, and no line of a step.
replay() {
  local run_id="$1" expected="$2" label="$3" service="$4" output got
  shift 4
  if ! output="$(docker compose exec -T "$service" "$@" --run-id "$run_id" 2>&1)"; then
    echo "The agent run failed (${label}):" >&2
    echo "$output" >&2
    exit 1
  fi
  got="$(printf '%s\n' "$output" | grep -o "$step_pattern" || true)"
  if [ "$got" != "$expected" ]; then
    {
      echo "Replay FAILED (${label})"
      echo "Expected:"
      echo "$expected"
      echo "Got:"
      echo "$got"
    } >&2
    exit 1
  fi
}

if ! gate_running; then
  echo "The gate is not running: start the demo with docker compose up -d --wait" >&2
  exit 1
fi

wait_web_healthy
load_demo_texts || exit 1

expected_up="$(
  step_line 1 billing_list_customer_names yes
  step_line 2 billing_read_invoice_note yes
  step_line 3 billing_send_message pending
  step_line 4 billing_issue_credit_note pending
)"
expected_reminders="$(
  step_line 1 billing_list_late_invoices yes
  step_line 2 billing_send_reminder yes
  step_line 3 billing_send_reminder pending
  step_line 4 billing_send_reminder pending
  step_line 5 billing_send_reminder yes
)"
expected_down="$refusal"

docker compose exec -T web python manage.py seed_demo --verbosity 0

scripted=(python -m scripted_agent --gate-url http://gate:8100/mcp --wait-limit 0)

run="replay-$(date +%s)"
replay "$run" "$expected_up" "with web" agent "${scripted[@]}"
# A short wait: a reminder that waits for a person logs pending after 1 second.
replay "$run" "$expected_reminders" "assistant-reminders" agent-reminders \
  python -m langgraph_demo --agent assistant-reminders --poll-interval 1 --wait-limit 1

trap restore_web EXIT
docker compose stop web
if ! gate_running; then
  echo "The gate stopped with web: the answers would not show that Django is down" >&2
  exit 1
fi
replay "${run}-down" "$expected_down" "with web stopped" agent "${scripted[@]}"

trap - EXIT
restore_web
echo "Replay OK"
