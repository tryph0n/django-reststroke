#!/usr/bin/env bash
# Checks the isolation of the running demo (compose.yaml): each agent (agent
# and agent-relances) reaches only the gate and shares no network with the
# other agent, no container but the gate and the tools reads the key of the
# tools, no container but the gate reads the key of the gate, and Django (web
# and scheduler) reaches neither the tools nor a key.
# With the sign-in override (COMPOSE_FILE=compose.yaml:compose.signin.yaml), it
# also checks that the gate reaches Keycloak, and that the agent, web and
# scheduler reach neither Keycloak nor the relay that publishes the gate on the
# host.
# Start the demo first: docker compose up -d --wait
# Usage: scripts/demo_check.sh
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

key=/run/secrets/billing_key
gate_key=/run/secrets/gate_key
handle_secret=/run/secrets/handle_secret
check="python -m demo_checks.isolation"

tools_id="$(docker compose ps -q tools)"
if [ -z "$tools_id" ]; then
  echo "The tools service is not running: start the demo with docker compose up -d --wait" >&2
  exit 1
fi
tool_ips="$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$tools_id")"

by_ip=()
for ip in $tool_ips; do
  by_ip+=(--no-reach "$ip:9001")
done

# Only the sign-in override has the keycloak service.
idp_reach=()
idp_no_reach=()
by_idp_ip=()
services="$(docker compose config --services)"
if grep -qx keycloak <<<"$services"; then
  idp_id="$(docker compose ps -q keycloak)"
  if [ -z "$idp_id" ]; then
    echo "The keycloak service is not running: start the demo with docker compose up -d --wait" >&2
    exit 1
  fi
  idp_reach=(--reach keycloak:8080)
  idp_no_reach=(--no-reach keycloak:8080)
  for ip in $(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$idp_id"); do
    by_idp_ip+=(--no-reach "$ip:8080")
  done
fi

if grep -qx gate-relay <<<"$services"; then
  relay_id="$(docker compose ps -q gate-relay)"
  if [ -z "$relay_id" ]; then
    echo "The gate-relay service is not running: start the demo with docker compose up -d --wait" >&2
    exit 1
  fi
  idp_no_reach+=(--no-reach gate-relay:8100)
  for ip in $(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}' "$relay_id"); do
    by_idp_ip+=(--no-reach "$ip:8100")
  done
fi

status=0
run() {
  local service="$1"
  shift
  echo "== $service"
  # shellcheck disable=SC2086
  docker compose exec -T "$service" $check "$@" || status=1
}

agent_checks=(--reach gate:8100 --no-reach tools:9001 "${by_ip[@]}"
  --no-reach web:8000 --no-reach db:5432 "${idp_no_reach[@]}" "${by_idp_ip[@]}"
  --no-file "$key" --no-file "$gate_key" --no-file "$handle_secret")
run agent "${agent_checks[@]}"
run agent-relances "${agent_checks[@]}"

# The networks of a container, one name on each line.
network_names() {
  local id
  id="$(docker compose ps -q "$1")"
  if [ -z "$id" ]; then
    echo "The $1 service is not running: start the demo with docker compose up -d --wait" >&2
    exit 1
  fi
  docker inspect --format '{{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{"\n"}}{{end}}' "$id" | sort
}

echo "== agent and agent-relances share no network"
# Each list is read on its own: an exit in a process substitution would not stop
# the script, so a missing service would give an empty list and "share nothing".
agent_networks="$(network_names agent)"
relances_networks="$(network_names agent-relances)"
shared="$(comm -12 <(printf '%s\n' "$agent_networks") <(printf '%s\n' "$relances_networks"))"
if [ -n "$shared" ]; then
  echo "FAIL the agents share a network: $shared"
  status=1
else
  echo "ok the agents share no network"
fi
run web --reach db:5432 --no-reach tools:9001 "${by_ip[@]}" \
  "${idp_no_reach[@]}" "${by_idp_ip[@]}" --no-file "$key" --no-file "$gate_key" \
  --no-file "$handle_secret"
run scheduler --no-reach tools:9001 "${by_ip[@]}" "${idp_no_reach[@]}" \
  "${by_idp_ip[@]}" --no-file "$key" --no-file "$gate_key" \
  --no-file "$handle_secret"
run gate --reach tools:9001 --reach web:8000 "${idp_reach[@]}" --file "$key" \
  --file "$gate_key" --file "$handle_secret"
exit "$status"
