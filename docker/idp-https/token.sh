#!/usr/bin/env bash
# Prints the access token of the user of the realm for a client (password
# grant, which only the test clients allow).
#   token.sh agent-program | other-agent
set -euo pipefail
cd "$(dirname "$0")"

client="${1:?client id: agent-program or other-agent}"
port="${IDP_HTTPS_PORT:-8443}"

curl -sf --cacert certs/ca.pem --resolve "idp.example:${port}:127.0.0.1" \
    --data-urlencode "grant_type=password" \
    --data-urlencode "client_id=${client}" \
    --data-urlencode "username=alice" \
    --data-urlencode "password=alice-test-password" \
    "https://idp.example:${port}/realms/gate-check/protocol/openid-connect/token" |
    jq -r .access_token
