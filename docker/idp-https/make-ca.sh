#!/usr/bin/env bash
# Makes a test certificate authority and, signed by it, the TLS certificate of
# Keycloak (idp.example) and the one of the proxy of the gate (gate.example), in
# ./certs, at each start: no private key sits in the repository, and the
# authority is in no default trust store, as the private authority of a host.
# Each certificate also covers localhost and 127.0.0.1.
set -euo pipefail
cd "$(dirname "$0")"

rm -rf certs
mkdir certs
cd certs

openssl req -x509 -newkey rsa:2048 -nodes -days 2 \
    -subj "/CN=reststroke test authority" \
    -addext "basicConstraints=critical,CA:TRUE" \
    -addext "keyUsage=critical,keyCertSign,cRLSign" \
    -keyout ca.key -out ca.pem 2>/dev/null

# Signs the certificate of the host name $1, written as $1 with the extension
# of its private key file.
sign() {
    local name="$1"
    openssl req -newkey rsa:2048 -nodes \
        -subj "/CN=${name}.example" \
        -keyout "${name}.key" -out "${name}.csr" 2>/dev/null
    printf '%s\n' \
        "subjectAltName=DNS:${name}.example,DNS:localhost,IP:127.0.0.1" \
        "basicConstraints=CA:FALSE" \
        "keyUsage=digitalSignature,keyEncipherment" \
        "extendedKeyUsage=serverAuth" > "${name}.ext"
    openssl x509 -req -in "${name}.csr" -CA ca.pem -CAkey ca.key -CAcreateserial \
        -days 2 -extfile "${name}.ext" -out "${name}.pem" 2>/dev/null
    # The container user of Keycloak is not the owner of this file.
    chmod 644 "${name}.key"
    rm -f "${name}.csr" "${name}.ext"
}

sign idp
sign gate
rm -f ca.srl ca.key
