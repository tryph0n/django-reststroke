#!/usr/bin/env bash
# The run of the sign-in mode of the gate against the real authorization server
# of this folder, as the guide sets a host: Keycloak over HTTPS, the gate behind
# a reverse proxy with TLS, https URLs and no allow_plain_http, the test
# authority trusted through SSL_CERT_FILE. It starts everything, runs the
# cases, and removes the containers and the generated files at the end, also
# when a step fails; a failure first prints the log of the gate and the one of
# the proxy. Exit 0 only when each case passed and none was skipped.
#
# Needs docker with compose, curl, jq, openssl and uv (the extra "gate").
#   COMPOSE_PROJECT_NAME  Compose project (default reststroke-idp-https)
#   IDP_HTTPS_PORT       port of Keycloak on 127.0.0.1 (default 8443)
#   GATE_PROXY_PORT      port of the proxy on 127.0.0.1 (default 9443)
#   GATE_PORT            port of the gate on 127.0.0.1 (default 18100)
#   TIMEOUT              seconds to wait for a service (default 240)
set -euo pipefail
cd "$(dirname "$0")"

export IDP_HTTPS_PORT="${IDP_HTTPS_PORT:-8443}"
export GATE_PROXY_PORT="${GATE_PROXY_PORT:-9443}"
export GATE_PORT="${GATE_PORT:-18100}"
timeout="${TIMEOUT:-240}"
total_cases=6
passed=0
gate_pid=""
log=certs/gate.log
body=certs/answer.body

cleanup() {
    local status=$?
    set +e
    stop_gate
    if ((status != 0)) && [ -f "$log" ]; then
        echo "The log of the gate:" >&2
        cat "$log" >&2
    fi
    # The proxy logs each request with its status, and the cause of a 502.
    if ((status != 0)) && [ -n "$(docker compose --profile gate ps -a -q proxy)" ]; then
        echo "The log of the proxy:" >&2
        docker compose --profile gate logs --no-color proxy >&2
    fi
    ./down.sh
    exit "$status"
}
trap cleanup EXIT

stop_gate() {
    if [ -n "$gate_pid" ]; then
        kill "$gate_pid" 2>/dev/null
        wait "$gate_pid" 2>/dev/null || true
        gate_pid=""
    fi
}

pass() {
    echo "ok: $1"
    passed=$((passed + 1))
}

fail() {
    echo "FAILED: $1" >&2
    exit 1
}

# curl that reaches the proxy and Keycloak by the names of their certificates
# and of the config, on the ports of this run, trusting the test authority only.
connect() {
    curl -sS --cacert certs/ca.pem \
        --connect-to "gate.example:443:127.0.0.1:${GATE_PROXY_PORT}" \
        --connect-to "idp.example:8443:127.0.0.1:${IDP_HTTPS_PORT}" "$@"
}

# Starts the gate with the config of the run (the two ports of this run), with
# the trust of the test authority when $1 is "trust", and waits until it answers
# 200 through the proxy. Any answer is not enough: until the gate listens, the
# proxy answers 502, and curl ends with 0 on it.
start_gate() {
    sed -e "s|^port = .*|port = ${GATE_PORT}|" \
        -e "s|localhost:8443|localhost:${IDP_HTTPS_PORT}|" gate.toml > gate.run.toml
    if [ "$1" = trust ]; then
        SSL_CERT_FILE="$PWD/certs/ca.pem" uv run --locked --extra gate \
            python -m reststroke.gate gate.run.toml > "$log" 2>&1 &
    else
        env -u SSL_CERT_FILE -u SSL_CERT_DIR uv run --locked --extra gate \
            python -m reststroke.gate gate.run.toml > "$log" 2>&1 &
    fi
    gate_pid=$!
    local deadline=$((SECONDS + timeout)) status=""
    until grep -q "gate starting" "$log"; do
        kill -0 "$gate_pid" 2>/dev/null || fail "the gate stopped at start"
        ((SECONDS < deadline)) || fail "the gate did not start within ${timeout} s"
        sleep 1
    done
    until status="$(connect -o /dev/null -w '%{http_code}' \
        https://gate.example/.well-known/oauth-protected-resource/mcp)" && [ "$status" = 200 ]; do
        kill -0 "$gate_pid" 2>/dev/null || fail "the gate stopped at start"
        ((SECONDS < deadline)) ||
            fail "the gate did not answer 200 through the proxy within ${timeout} s (last status: ${status})"
        sleep 1
    done
}

# Prints the HTTP status of an MCP initialize, with the token $1 (none: no
# header), and keeps the body of the answer in $body.
initialize() {
    local auth=()
    [ -z "$1" ] || auth=(-H "Authorization: Bearer $1")
    rm -f "$body"
    connect -o "$body" -w '%{http_code}' "${auth[@]}" \
        -H 'Content-Type: application/json' \
        -H 'Accept: application/json, text/event-stream' \
        -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"check","version":"1"}}}' \
        https://gate.example/mcp
}

# Fails with the message $3 unless an MCP initialize with the token $1 gets the
# status $2. The message adds the status that came and the start of the body,
# so that a 502 of the proxy and a refusal of the gate read apart.
expect_initialize() {
    local status
    status="$(initialize "$1")" || true
    [ "$status" = "$2" ] ||
        fail "$3 (status: ${status:-none}; body: $(head -c 300 "$body" 2>/dev/null | tr -s '\r\n' ' '))"
}

IDP_HTTPS_PORT="$IDP_HTTPS_PORT" TIMEOUT="$timeout" ./up.sh

# Secrets of the run, in certs/ (removed by down.sh): no secret sits in the repository.
uv run --locked --extra gate python -m reststroke.gate.new_handle_secret certs/handle.secret
head -c 24 /dev/urandom | base64 > certs/reststroke.secret
head -c 24 /dev/urandom | base64 > certs/tool.secret

docker compose --profile gate up -d proxy

agent_token="$(./token.sh agent-program)"
other_token="$(./token.sh other-agent)"
[ -n "$agent_token" ] && [ -n "$other_token" ] || fail "no token from Keycloak"

start_gate trust

expect_initialize "$agent_token" 200 "initialize with the token of the listed client is not 200"
pass "initialize with the token of the listed client: 200"

expect_initialize "$other_token" 401 "the token of the other client is not 401"
pass "the token of the other client: 401"

headers="$(connect -D - -o /dev/null -H 'Content-Type: application/json' \
    -H 'Accept: application/json, text/event-stream' -d '{}' https://gate.example/mcp)"
grep -q '^HTTP/[0-9.]* 401' <<<"$headers" || fail "a request with no token is not 401"
pointer="$(sed -n 's/^[Ww][Ww][Ww]-[Aa]uthenticate:.*resource_metadata="\([^"]*\)".*/\1/p' <<<"$headers" | tr -d '\r')"
[ "$pointer" = "https://gate.example/.well-known/oauth-protected-resource/mcp" ] ||
    fail "the 401 has no pointer to the metadata (got: '${pointer}')"
pass "no token: 401 with the pointer to the protected resource metadata"

metadata="$(connect "$pointer")"
[ "$(jq -r .resource <<<"$metadata")" = "https://gate.example/mcp" ] ||
    fail "the metadata does not give the https resource_url"
[ "$(jq -r '.authorization_servers[0]' <<<"$metadata")" = "https://idp.example:8443/realms/gate-check" ] ||
    fail "the metadata does not give the https issuer"
pass "the metadata over https gives the https resource_url and the https issuer"

grep -q "gate starting on .* in sign-in mode" "$log" || fail "no start line in sign-in mode"
! grep -q "plain_http" "$log" || fail "the log of the gate holds a plain_http warning"
pass "the log holds the start line in sign-in mode and no plain_http warning"

stop_gate
start_gate no-trust
expect_initialize "$agent_token" 401 "without the trust of the test authority, the token is not 401"
grep -q "^WARNING .* signing_keys_fetch_failed " "$log" || fail "no signing_keys_fetch_failed warning in the log"
pass "without the trust of the test authority: 401 and the warning signing_keys_fetch_failed"

((passed == total_cases)) || fail "${passed} cases passed of ${total_cases}"
echo "All ${total_cases} cases passed."
