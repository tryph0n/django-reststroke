#!/usr/bin/env bash
# Stops Keycloak and the proxy, removes their containers and the network, and
# the generated files (certificates, secrets, config and log of the run).
set -euo pipefail
cd "$(dirname "$0")"

docker compose --profile '*' down --volumes --remove-orphans
rm -rf certs gate.run.toml
