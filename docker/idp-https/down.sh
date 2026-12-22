#!/usr/bin/env bash
# Stops Keycloak, removes its container and network, and the generated
# certificates.
set -euo pipefail
cd "$(dirname "$0")"

docker compose down --volumes --remove-orphans
rm -rf certs
