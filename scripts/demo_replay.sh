#!/usr/bin/env bash
# Replays the scripted agent on the running demo (compose.yaml) and checks the
# answers of its log: with Django up (read by rule, then two calls that wait for
# a person), then with web stopped (the gate refuses the HTTP request). web is started
# again at the end, whatever the result, and waits until it is healthy (up to
# WEB_WAIT_LIMIT seconds, 120 by default; the script then exits 1), so a second
# run can follow at once. It also waits for web to be healthy before it starts.
# It runs seed_demo first, so the budget of the rule that accepts names starts
# again.
# Start the demo first: docker compose up -d --wait
# Usage: scripts/demo_replay.sh
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

expected_up="Étape 1, outil billing_list_customer_names : yes
Étape 2, outil billing_read_invoice_note : yes
Étape 3, outil billing_send_message : pending
Étape 4, outil billing_issue_credit_note : pending"

expected_down="Refus de la porte"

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
# starts with "Refus de la porte", and no line of a step.
replay() {
  local run_id="$1" expected="$2" label="$3" output got
  if ! output="$(docker compose exec -T agent python -m scripted_agent \
    --gate-url http://gate:8100/mcp --run-id "$run_id" --wait-limit 0 2>&1)"; then
    echo "The agent run failed (${label}):" >&2
    echo "$output" >&2
    exit 1
  fi
  got="$(printf '%s\n' "$output" | grep -o '^Étape .*\|^Refus de la porte' || true)"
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
docker compose exec -T web python manage.py seed_demo --verbosity 0

run="replay-$(date +%s)"
replay "$run" "$expected_up" "with web"

trap restore_web EXIT
docker compose stop web
if ! gate_running; then
  echo "The gate stopped with web: the answers would not show that Django is down" >&2
  exit 1
fi
replay "${run}-down" "$expected_down" "with web stopped"

trap - EXIT
restore_web
echo "Replay OK"
