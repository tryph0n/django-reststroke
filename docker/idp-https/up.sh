#!/usr/bin/env bash
# Starts Keycloak over HTTPS and returns when it answers, or exits 1 with the
# Keycloak log after TIMEOUT seconds (default 240); the container then stays, so
# run ./down.sh (check.sh does).
#   COMPOSE_PROJECT_NAME  Compose project (default reststroke-idp-https)
#   IDP_HTTPS_PORT       port published on 127.0.0.1 (default 8443)
#   TIMEOUT              seconds to wait (default 240)
set -euo pipefail
cd "$(dirname "$0")"

port="${IDP_HTTPS_PORT:-8443}"
timeout="${TIMEOUT:-240}"
discovery="https://idp.example:${port}/realms/gate-check/.well-known/openid-configuration"

./make-ca.sh
docker compose up -d

deadline=$((SECONDS + timeout))
until curl -sf --cacert certs/ca.pem --resolve "idp.example:${port}:127.0.0.1" \
    -o /dev/null "$discovery"; do
    if ((SECONDS >= deadline)); then
        echo "Keycloak did not answer ${discovery} within ${timeout} s; its log:" >&2
        docker compose logs --no-color keycloak >&2
        exit 1
    fi
    sleep 2
done
echo "Keycloak answers at ${discovery}"
