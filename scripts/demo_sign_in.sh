#!/usr/bin/env bash
# Runs the scripted agent on the running sign-in mode (compose.yaml plus
# compose.signin.yaml) and checks three runs:
# - with the token of alice@acme.example: the answers of the replay with
#   Django up, and each stored call reads "proven by a sign-in";
# - with the token of eve@acme.example, who has a Keycloak account and none
#   in reststroke: the gate answers not_allowed to each call, and no call is stored;
# - with no token (a bare request, then the agent key in the header): the gate
#   answers 401 and no call is stored.
# A token goes from the curl command to the agent only through the environment
# of a command, never an argument, and the script never prints it on purpose.
# Under GitHub Actions the script masks each token in the log (::add-mask::)
# before any run uses it. It never runs with set -x. A token is fetched just
# before its run, because the access tokens of the realm have a short life.
# Start the mode first, with seed_demo not needed (the script runs it):
#   COMPOSE_FILE=compose.yaml:compose.signin.yaml docker compose up -d --wait
# The expected lines are in the language of the demo (DEMO_LANGUAGE, read from the
# web service: scripts/demo_texts.sh); the CI plays the French demo only.
# Usage: COMPOSE_FILE=compose.yaml:compose.signin.yaml scripts/demo_sign_in.sh
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
# shellcheck source=scripts/demo_texts.sh
source "$root/scripts/demo_texts.sh"

token_url="${TOKEN_URL:-http://127.0.0.1:8080/realms/demo/protocol/openid-connect/token}"
gate_url=http://gate:8100/mcp

fail() {
  echo "$1" >&2
  exit 1
}

# mask <token>: asks the Actions runner to hide the token in the log. It runs in
# the main flow, never inside a command substitution, so the runner reads it.
mask() {
  if [ "${GITHUB_ACTIONS:-}" = true ]; then
    echo "::add-mask::$1"
  fi
  return 0
}

# The password grant of the realm: the demo users all have the password demo.
# The token goes to the variable of the caller, never to the output.
token_of() {
  local user="$1" body token
  body="$(curl -sS --fail-with-body -d grant_type=password -d client_id=demo-agent \
    -d "username=$user" -d password=demo "$token_url")" ||
    fail "No token for $user: is the sign-in mode up (docker compose up -d --wait)?"
  token="$(jq -er .access_token <<<"$body")" || fail "The answer for $user holds no access token"
  printf '%s' "$token"
}

# agent <run id> <expected lines> [token]: the lines of the log of the agent.
agent() {
  local run_id="$1" expected="$2" token="${3-}" output got
  local options=(--gate-url "$gate_url" --run-id "$run_id" --wait-limit 0 --show-reason)
  if [ -n "$token" ]; then
    options+=(--token-env AGENT_USER_TOKEN)
  fi
  if ! output="$(AGENT_USER_TOKEN="$token" docker compose exec -T -e AGENT_USER_TOKEN agent \
    python -m scripted_agent "${options[@]}" 2>&1)"; then
    echo "The agent run failed ($run_id):" >&2
    echo "$output" >&2
    exit 1
  fi
  got="$(printf '%s\n' "$output" | grep -o "$step_pattern" || true)"
  if [ "$got" != "$expected" ]; then
    {
      echo "FAILED ($run_id)"
      echo "Expected:"
      echo "$expected"
      echo "Got:"
      echo "$got"
    } >&2
    exit 1
  fi
}

# proofs <run id>: the stored calls of the run, as proof:count, comma-separated.
proofs() {
  docker compose exec -T web python manage.py shell -c "
from collections import Counter
from reststroke.models import Call
rows = Counter(Call.objects.filter(session__reference='scripted-agent-$1').values_list('requester_proof', flat=True))
print(','.join(f'{proof}:{count}' for proof, count in sorted(rows.items())))
"
}

expect_proofs() {
  local run_id="$1" expected="$2" got
  got="$(proofs "$run_id" | tail -n 1)"
  [ "$got" = "$expected" ] || fail "Stored calls of $run_id: expected '$expected', got '$got'"
}

if ! command -v jq >/dev/null 2>&1; then
  echo "jq is not installed: this script needs it to read the access tokens" >&2
  exit 1
fi
[ -n "$(docker compose ps --status running -q gate)" ] ||
  fail "The gate is not running: start the mode with docker compose up -d --wait"
[ -n "$(docker compose ps --status running -q keycloak)" ] ||
  fail "Keycloak is not running: set COMPOSE_FILE=compose.yaml:compose.signin.yaml"

load_demo_texts || exit 1

expected_with_an_account="$(
  step_line 1 billing_list_customer_names yes
  step_line 2 billing_read_invoice_note yes
  step_line 3 billing_send_message pending
  step_line 4 billing_issue_credit_note pending
)"
expected_with_no_account="$(
  step_line 1 billing_list_customer_names no not_allowed
  step_line 2 billing_read_invoice_note no not_allowed
  step_line 4 billing_issue_credit_note no not_allowed
)"
expected_refusal="$refusal"

docker compose exec -T web python manage.py seed_demo --verbosity 0

stamp="$(date +%s)"

token="$(token_of alice@acme.example)"
mask "$token"
agent "signin-$stamp-with-an-account" "$expected_with_an_account" "$token"
expect_proofs "signin-$stamp-with-an-account" "proven:4"
echo "alice@acme.example: the answers of the replay, 4 calls proven by a sign-in"

token="$(token_of eve@acme.example)"
mask "$token"
agent "signin-$stamp-with-no-account" "$expected_with_no_account" "$token"
expect_proofs "signin-$stamp-with-no-account" ""
echo "eve@acme.example: not_allowed for each call, no call stored"

status="$(docker compose exec -T agent python -c "
import urllib.error, urllib.request
request = urllib.request.Request('$gate_url', data=b'{}', headers={'Content-Type': 'application/json'})
try:
    urllib.request.urlopen(request)
except urllib.error.HTTPError as error:
    print(error.code)
")"
[ "$status" = 401 ] || fail "A request with no token: expected 401, got '$status'"
agent "signin-$stamp-none" "$expected_refusal"
expect_proofs "signin-$stamp-none" ""
echo "no token: 401 at the gate, no call stored"
echo "Sign-in OK"
