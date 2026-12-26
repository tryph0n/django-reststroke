# Run the gate across machines

When the {term}`agents <agent>`, reststroke or the {term}`tool servers <tool server>` run on other machines than the {term}`gate`, each link between machines needs TLS. This page puts a proxy with TLS in front of the gate and offers a hybrid key exchange on each link. It then checks the group that each proxy chooses.

## Before you start

- A gate that runs on one machine, with its config file: [Run the gate and add an agent](gate-and-agent.md).
- A reverse proxy for TLS, such as nginx, with a certificate for the public name of the gate.

## 1. Put a reverse proxy with TLS in front of the gate

The gate serves plain HTTP, so a proxy gives TLS. The check "Sign-in mode over HTTPS" of the repository runs this nginx block in front of a gate (`docker/idp-https/proxy.conf.template`):

```nginx
server {
    listen 127.0.0.1:${GATE_PROXY_PORT} ssl;
    server_name gate.example;

    ssl_certificate /certs/gate.pem;
    ssl_certificate_key /certs/gate.key;
    ssl_protocols TLSv1.3;

    location / {
        proxy_pass http://127.0.0.1:${GATE_PORT};
        # The gate checks the Host header: gate.example is in its allowed_hosts.
        proxy_set_header Host $host;
        # MCP streams its answers, and a tool call can last long.
        proxy_buffering off;
        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }
}
```

The proxy now passes each request to the gate, with the Host header of the request.

- Replace the two variables with the port of the proxy and the port of the gate, and the paths with those of your certificate. In production, the proxy listens on the address that the agents reach, not on 127.0.0.1.
- Keep `proxy_buffering off` and the read and send timeouts of at least 300 s. {term}`MCP` streams its answers, and a {term}`tool call` can last that long.
- The block sets no key exchange group: step 3 sets it, and [Check that it works](#check-that-it-works) reads it.

## 2. Allow the public name of the gate

The gate answers HTTP 421 to a Host header that it does not allow. Add the name that the proxy forwards to the top level of the config file of the gate:

```toml
allowed_hosts = ["gate.example"]
```

Start the gate again. The agents now reach it at `https://gate.example/mcp`.

They use this `https://` URL, because an agent sends its {term}`agent key`, or the {term}`token` of the user, as a bearer token. The rules of the list are in [`allowed_hosts`](../reference/gate-config.md#allowed-hosts).

## 3. Offer the hybrid key exchange

The protection of each link between machines is the one of the proxy or the VPN. Its public-key key exchange may fall to a future quantum computer or to new cryptanalysis. Traffic recorded today could then be read.

Set each TLS proxy to offer the group `X25519MLKEM768`, a hybrid of X25519 and ML-KEM. Set it on the proxy in front of the gate, of reststroke and of each tool server on another machine.

A recorder reads nothing while X25519 or ML-KEM holds ([RFC 10024, section 3](https://www.rfc-editor.org/rfc/rfc10024.html#section-3)). If both fall, a recorder reads the traffic.

- OpenSSL 3.5 or later [offers it by default](https://github.com/openssl/openssl/blob/openssl-3.5/NEWS.md), and nginx takes the default list of its OpenSSL ([`ssl_ecdh_curve auto`](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#ssl_ecdh_curve)).
- Go 1.24 or later [offers it by default](https://go.dev/doc/go1.24#cryptotlspkgcryptotls).
- The gate is the TLS client of reststroke and of each tool server. So the Python that runs the gate must link OpenSSL 3.5 or later.

A client or a server without the group falls back to X25519 with no error, so only [the check](#check-that-it-works) shows the group.

## 4. Use HTTPS toward reststroke and the tool servers

Use an `https://` address in `reststroke_url` and in the `url` of each tool server on another machine:

```toml
reststroke_url = "https://app.example/reststroke/"

[servers.docs]
url = "https://tools.example/mcp"
key_file = "/run/secrets/docs.key"
```

Anyone who reads the {term}`gate key` on the link acts as the gate, and the gate sends each {term}`tool key` as a bearer token. A call that the gate cannot send to reststroke, for example to a certificate that it does not trust, gives the agent `no_answer`. The log line `reststroke gave no usable answer` then names the error type.

- The links of the gate trust the authorities of `SSL_CERT_FILE`, else those of `SSL_CERT_DIR`, else the system store of the machine. The gate reads these variables at each call.
- `SSL_CERT_FILE` replaces the system store; it does not add to it. With a private authority for reststroke, the file holds that authority, and the public authorities too for a tool server that uses a public one.
- A file or a folder that cannot be read refuses each call, with the error type in the log.
- The proxies of the environment (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`) are not used on the link to reststroke. The tool links use them.

## 5. Run the gate with a restart policy

Run the gate under a service manager or a container runtime that starts it again when it ends. A restart keeps the {term}`handles <handle>` ([step 10 of the gate guide](gate-and-agent.md#10-read-what-the-agent-gets-back)). It ends the MCP sessions of the agents, because they live in the memory of one process.

Several instances of one gate share one {term}`handle secret`, and need a routing that keeps each MCP session on its instance.

## Check that it works

On the machine of the gate, run this command with the Python of the gate. The version must be 3.5 or later ([`ssl.OPENSSL_VERSION`](https://docs.python.org/3.15/library/ssl.html#ssl.OPENSSL_VERSION)):

```sh
python -c "import ssl; print(ssl.OPENSSL_VERSION)"
```

To read the group that a proxy chooses, save this script as `tls_group.py`. Run it with Python 3.15 or later, linked with OpenSSL 3.5 or later, because [`SSLSocket.group()`](https://docs.python.org/3.15/library/ssl.html#ssl.SSLSocket.group) needs 3.15. It opens a TLS connection and prints the OpenSSL version, the TLS version and the group:

```python
import socket
import ssl
import sys

host, port = sys.argv[1], int(sys.argv[2])
context = ssl.create_default_context()
if len(sys.argv) > 3:
    context.load_verify_locations(sys.argv[3])
with socket.create_connection((host, port)) as sock:
    with context.wrap_socket(sock, server_hostname=host) as tls:
        print(ssl.OPENSSL_VERSION, tls.version(), tls.group())
```

```sh
python tls_group.py gate.example 443
```

The line must end with `TLSv1.3 X25519MLKEM768`; with `x25519`, one side lacks the group. The third argument is a file of trusted certificates, for a proxy with a private certificate. Run it for the proxy of the gate, of reststroke and of each tool server.

Then check that a request reaches the gate through the proxy:

```sh
curl -s -o /dev/null -w '%{http_code}\n' https://gate.example/mcp
```

The command prints `401`, because the request has no agent key.

## Limits

- **The link to the model provider.** reststroke is not on it, and cannot protect it or check it. The provider runs the other side, and the agent sends it the tool arguments and results. Give the {term}`agent program` a TLS library that offers `X25519MLKEM768`, and read the group of its provider with `tls_group.py`.
- **The cost of the requests.** One request of the agent can cost several requests to reststroke, by the mode and the step of the call: before you set a request limit on reststroke, count them with the table [The requests that a call costs](../reference/gate-behaviour.md#the-requests-that-a-call-costs). A proxy in front of the gate can limit the request rate of the agents.
- **No secret in a URL.** Put no secret in `reststroke_url` or in the `url` of a tool server. The HTTP client of the gate logs each request URL at the level INFO, the default level of the gate ([Send the logs](send-the-logs.md)).
- **The memory.** The gate keeps nothing for a waiting call: reststroke stores each call, and the handle carries what the {term}`come back` checks. So the waiting calls do not grow the memory of the gate.

## See also

- [The config file of the gate](../reference/gate-config.md): `allowed_hosts`, `reststroke_url` and the `url` of each tool server.
- [Set up the sign-in mode for production](sign-in-production.md): the {term}`authorization server`, its TLS and the trust of its authority.
- [Security model, "No TLS in the gate"](../explanation/security-model.md#no-tls-in-the-gate) and ["The MCP sessions"](../explanation/security-model.md#the-mcp-sessions).
- [A restart of the gate](operator-tasks.md#a-restart-of-the-gate): what the agents see after a restart.
