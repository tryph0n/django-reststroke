#!/usr/bin/env bash
# Makes a test certificate authority and the TLS certificate of Keycloak in
# ./certs, at each start: no private key sits in the repository, and the
# authority is in no default trust store, as the private authority of a host.
# The certificate covers idp.example (the host name of Keycloak, so the iss of
# its tokens), localhost and 127.0.0.1.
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

openssl req -newkey rsa:2048 -nodes \
    -subj "/CN=idp.example" \
    -keyout idp.key -out idp.csr 2>/dev/null

printf '%s\n' \
    "subjectAltName=DNS:idp.example,DNS:localhost,IP:127.0.0.1" \
    "basicConstraints=CA:FALSE" \
    "keyUsage=digitalSignature,keyEncipherment" \
    "extendedKeyUsage=serverAuth" > idp.ext

openssl x509 -req -in idp.csr -CA ca.pem -CAkey ca.key -CAcreateserial \
    -days 2 -extfile idp.ext -out idp.pem 2>/dev/null

# The container user of Keycloak is not the owner of these files.
chmod 644 idp.key
rm -f idp.csr idp.ext ca.srl ca.key
