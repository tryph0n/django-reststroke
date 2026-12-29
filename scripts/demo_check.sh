#!/usr/bin/env bash
# Checks the isolation of the running demo (compose.yaml): each agent (agent
# and agent-reminders) reaches only the gate and shares no network with the
# other agent, no agent reads the key of the tools, the key of the gate or the
# handle secret of the gate, the gate reads all three, and Django (web and
# scheduler) reaches no tool and reads none of them. The MCP Inspector reaches
# the gate and none of the others, and its relay reaches only the Inspector.
# Which containers mount the key of the tools is set in compose.yaml and is not
# checked here.
# With the sign-in override (COMPOSE_FILE=compose.yaml:compose.signin.yaml), it
# also checks that the gate reaches Keycloak, and that the agent, web and
# scheduler reach neither Keycloak nor the relay that publishes the gate on the
# host.
# With the real override (COMPOSE_FILE=compose.yaml:compose.real.yaml), it also
# checks that each agent reaches the egress proxy, that the proxy tunnels only
# to the model provider, that each agent makes the TLS handshake with the
# provider through the proxy, with the trust of its client of the model (no request and no
# key is sent; an image with no certificate authorities fails here), that no
# agent reaches the provider without the proxy (by name or by address), and that
# no agent shares a network with the network of the proxy that leaves Docker,
# and that only the two agents read the key of the model provider (the secret
# anthropic_key).
# The Inspector and its relay run no Python: it checks the Inspector with its
# node and its relay with its nc, with the same targets as the agents (a name
# that does not resolve counts as not reached, so the tools and Keycloak are
# also given by address). A check that cannot run fails the script.
# Start the demo first: docker compose up -d --wait
# Usage: scripts/demo_check.sh
set -euo pipefail

root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

key=/run/secrets/billing_key
gate_key=/run/secrets/gate_key
handle_secret=/run/secrets/handle_secret
model_key=/run/secrets/anthropic_key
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

# Only the real override has the egress proxy. Its allow list is read from the
# proxy, so that each entry gets its checks; api.anthropic.com:443 is also fixed
# here as an expected entry, so that a removal fails a check.
expected_target=api.anthropic.com:443
proxy_targets=()
proxy_allow=()
proxy_reach=()
proxy_no_reach=()
agent_model_key=()
if grep -qx egress-proxy <<<"$services"; then
  proxy_id="$(docker compose ps -q egress-proxy)"
  if [ -z "$proxy_id" ]; then
    echo "The egress-proxy service is not running: start the demo with docker compose up -d --wait" >&2
    exit 1
  fi
  proxy_reach=(--reach egress-proxy:3128)
  agent_model_key=(--file "$model_key")
  mapfile -t proxy_targets < <(docker compose exec -T egress-proxy python -c \
    'from egress_proxy.proxy import ALLOWED; print(*sorted(ALLOWED), sep="\n")')
  if ! printf '%s\n' "${proxy_targets[@]}" | grep -qxF "$expected_target"; then
    echo "FAIL the allow list of the proxy lacks $expected_target"
    status=1
  fi
  for target in "${proxy_targets[@]}"; do
    host="${target%:*}"
    port="${target##*:}"
    other_port=80
    if [ "$port" = 80 ]; then other_port=81; fi
    proxy_allow+=(--allow "$target" --deny "$host:$other_port" --deny "$host.example.net:$port")
    proxy_no_reach+=(--no-reach "$target")
    for ip in $(getent ahostsv4 "$host" | awk '{print $1}' | sort -u); do
      proxy_no_reach+=(--no-reach "$ip:$port")
    done
  done
  # The address of the proxy on its outside network: an agent must not reach it.
  for ip in $(docker inspect --format '{{range $name, $net := .NetworkSettings.Networks}}{{$name}} {{$net.IPAddress}}{{"\n"}}{{end}}' "$proxy_id" | awk '$1 ~ /egress-out$/ {print $2}'); do
    proxy_no_reach+=(--no-reach "$ip:3128")
  done
fi

run() {
  local service="$1"
  shift
  echo "== $service"
  # shellcheck disable=SC2086
  docker compose exec -T "$service" $check "$@" || status=1
}

others_no_reach=(--no-reach tools:9001 "${by_ip[@]}"
  --no-reach web:8000 --no-reach db:5432 "${idp_no_reach[@]}" "${by_idp_ip[@]}")
agent_checks=(--reach gate:8100 "${others_no_reach[@]}"
  --no-file "$key" --no-file "$gate_key" --no-file "$handle_secret"
  "${proxy_no_reach[@]}")
run agent "${agent_checks[@]}" "${proxy_reach[@]}" "${agent_model_key[@]}"
run agent-reminders "${agent_checks[@]}" "${proxy_reach[@]}" "${agent_model_key[@]}"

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

echo "== agent and agent-reminders share no network"
# Each list is read on its own: an exit in a process substitution would not stop
# the script, so a missing service would give an empty list and "share nothing".
agent_networks="$(network_names agent)"
reminders_networks="$(network_names agent-reminders)"
shared="$(comm -12 <(printf '%s\n' "$agent_networks") <(printf '%s\n' "$reminders_networks"))"
if [ -n "$shared" ]; then
  echo "FAIL the agents share a network: $shared"
  status=1
else
  echo "ok the agents share no network"
fi
if [ ${#proxy_reach[@]} -gt 0 ]; then
  echo "== the proxy tunnels only the targets of its allow list"
  for service in agent agent-reminders; do
    echo "== $service"
    docker compose exec -T "$service" python -m demo_checks.egress \
      --proxy egress-proxy:3128 "${proxy_allow[@]}" \
      --deny example.com:443 --handshake "$expected_target" || status=1
  done
  echo "== no agent shares a network with the network of the proxy that leaves Docker"
  outside="$(network_names egress-proxy | grep -E '(^|_)egress-out$' || true)"
  if [ -z "$outside" ]; then
    echo "FAIL the proxy is on no egress-out network"
    status=1
  elif printf '%s\n%s\n' "$agent_networks" "$reminders_networks" | grep -qxF "$outside"; then
    echo "FAIL an agent is on $outside"
    status=1
  else
    echo "ok no agent is on $outside"
  fi
fi
# From inside the Inspector, with its node: a connection that fails or times
# out is "not reached"; an error of the script, or no node, exits 1.
inspector_check='const net = require("net");
const args = process.argv.slice(1);
const reaches = (address) => new Promise((resolve) => {
  const cut = address.lastIndexOf(":");
  const socket = net.connect({
    host: address.slice(0, cut), port: Number(address.slice(cut + 1)), timeout: 2000,
  });
  socket.once("connect", () => { socket.destroy(); resolve(true); });
  socket.once("timeout", () => { socket.destroy(); resolve(false); });
  socket.once("error", () => resolve(false));
});
(async () => {
  let failed = false;
  for (let i = 0; i < args.length; i += 2) {
    const wanted = args[i] === "--reach";
    if (!wanted && args[i] !== "--no-reach") throw new Error("unknown option " + args[i]);
    const passed = (await reaches(args[i + 1])) === wanted;
    console.log((passed ? "ok " : "FAIL ") + (wanted ? "reaches " : "does not reach ") + args[i + 1]);
    if (!passed) failed = true;
  }
  process.exit(failed ? 1 : 0);
})();'
echo "== inspector"
docker compose exec -T inspector node -e "$inspector_check" -- \
  --reach gate:8100 "${others_no_reach[@]}" || status=1

# From inside the relay of the Inspector, with its nc (BusyBox): status 0 is
# "reached", 1 is "not reached", and any other status (no nc, no container) is
# a check that cannot run.
nc_check() {
  local wanted="$1" address="$2" code=0 label="reaches"
  if [ "$wanted" = no-reach ]; then label="does not reach"; fi
  docker compose exec -T inspector-relay nc -z -w 2 "${address%:*}" "${address##*:}" \
    >/dev/null 2>&1 || code=$?
  if [ "$code" -gt 1 ]; then
    echo "FAIL cannot check $address (status $code)"
    status=1
  elif { [ "$wanted" = reach ] && [ "$code" -eq 0 ]; } ||
    { [ "$wanted" = no-reach ] && [ "$code" -eq 1 ]; }; then
    echo "ok $label $address"
  else
    echo "FAIL $label $address"
    status=1
  fi
}
echo "== inspector-relay"
nc_check reach inspector:6274
nc_check no-reach gate:8100
set -- "${others_no_reach[@]}"
while [ $# -gt 0 ]; do
  nc_check no-reach "$2"
  shift 2
done
run web --reach db:5432 --no-reach tools:9001 "${by_ip[@]}" \
  "${idp_no_reach[@]}" "${by_idp_ip[@]}" --no-file "$key" --no-file "$gate_key" \
  --no-file "$handle_secret" --no-file "$model_key"
run scheduler --no-reach tools:9001 "${by_ip[@]}" "${idp_no_reach[@]}" \
  "${by_idp_ip[@]}" --no-file "$key" --no-file "$gate_key" \
  --no-file "$handle_secret" --no-file "$model_key"
run gate --reach tools:9001 --reach web:8000 "${idp_reach[@]}" --file "$key" \
  --file "$gate_key" --file "$handle_secret" --no-file "$model_key"
run tools --no-file "$model_key"
if [ ${#proxy_reach[@]} -gt 0 ]; then
  run egress-proxy --no-file "$model_key"
fi
exit "$status"
