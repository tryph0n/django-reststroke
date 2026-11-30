#!/usr/bin/env bash
# Checks the isolation of the running demo (compose.yaml): the agent reaches
# only the gate, no container but the gate and the tools reads the key of the
# tools, no container but the gate reads the key of the gate, and Django (web,
# worker and scheduler) reaches neither the tools nor a key.
# Start the demo first: docker compose up -d --wait
# Usage: scripts/demo_check.sh
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

key=/run/secrets/billing_key
gate_key=/run/secrets/gate_key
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

status=0
run() {
  local service="$1"
  shift
  echo "== $service"
  # shellcheck disable=SC2086
  docker compose exec -T "$service" $check "$@" || status=1
}

run agent --reach gate:8100 --no-reach tools:9001 "${by_ip[@]}" \
  --no-reach web:8000 --no-reach db:5432 --no-file "$key" --no-file "$gate_key"
run web --reach db:5432 --no-reach tools:9001 "${by_ip[@]}" --no-file "$key" \
  --no-file "$gate_key"
run worker --no-reach tools:9001 "${by_ip[@]}" --no-file "$key" \
  --no-file "$gate_key"
run scheduler --no-reach tools:9001 "${by_ip[@]}" --no-file "$key" \
  --no-file "$gate_key"
run gate --reach tools:9001 --reach web:8000 --file "$key" --file "$gate_key"
exit "$status"
