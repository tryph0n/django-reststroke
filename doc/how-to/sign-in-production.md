# Set up the sign-in mode for production

This page tells what the authorization server must give the gate in sign-in mode ([step 12 of "Run the gate and add an agent"](gate-and-agent.md#12-connect-an-authorization-server)), and how to set it at Keycloak; then what to set at the gate and around it: the proxy with TLS, the values of `[sign_in]`, the trust of a private authority, agent programs that the server does not know, and the steps that end an access at once. Keycloak is the only server that it covers. The Keycloak settings are those of Keycloak 26.8.2, the version that [`docker/idp-https`](https://github.com/tryph0n/django-reststroke/tree/main/docker/idp-https) runs in the checks of reststroke; its realm file, [`realm.json`](https://github.com/tryph0n/django-reststroke/blob/main/docker/idp-https/realm.json), sets each Keycloak setting below, except where the text says that it differs. The links go to the Keycloak documentation of the latest version (the text was read on 26.8.2 and 26.8.4).

## What the authorization server must give the gate

### Each endpoint over HTTPS, with the hybrid key exchange

MCP requires HTTPS for each endpoint of the authorization server ([Communication Security](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization#communication-security)), and the gate refuses an `http` URL in `[sign_in]` at start.

Check the hybrid key exchange of the section [Agents on other machines](gate-and-agent.md#agents-on-other-machines) on the TLS of the authorization server too, with the same script. The browser of the user and the agent program connect to the server directly. Whoever records this traffic and later breaks the key exchange can read the password (when the server asks for one), the authorization code and the tokens.

A Keycloak that serves TLS itself is expected to give `x25519` in this check, because the Keycloak image runs on Java 21 ([Dockerfile](https://github.com/keycloak/keycloak/blob/26.8.2/quarkus/container/Dockerfile#L20)), and Java offers the hybrid group only from Java 27 ([JEP 527](https://openjdk.org/jeps/527)). The Keycloak of `docker/idp-https` gives `x25519` too. When the check shows `x25519`, end TLS at a proxy that offers `X25519MLKEM768` in front of Keycloak, and set Keycloak for that proxy: [re-encrypt or edge termination](https://www.keycloak.org/server/reverseproxy#_tls_termination_modes), not passthrough, because with passthrough Keycloak still ends the TLS and the group stays `x25519`.

Set the host name of Keycloak to its public `https` name ([hostname option](https://www.keycloak.org/server/hostname#_the_importance_of_setting_the_hostname_option)). Keycloak writes it in `iss`, which must equal `issuer` of the gate exactly, and an explicit host name stops a fraudulent issuer.

The run of `docker/idp-https` serves TLS from Keycloak itself, with no proxy, because it does not check the key exchange group of a server.

### The gate URL in `aud`

A token for the gate holds the value of `audience` in `aud`. At Keycloak, add an [Audience mapper](https://www.keycloak.org/securing-apps/mcp-authz-server#_without_resource_indicators_for_oauth_2_0) to each agent program client, or to a client scope that it uses: set Included Custom Audience to the gate URL (`audience`), and Add to access token on. Keycloak supports resource indicators only as an experimental feature, and without it Keycloak does not read the `resource` parameter that the client sends ([Token audience binding](https://www.keycloak.org/securing-apps/mcp-authz-server#_token_audience_binding_and_validation)); the mapper gives the same `aud` whatever the client sends. The realm of the checks sets the mapper on both clients (`gate-audience`).

### One person for each value of `requester_claim`

reststroke finds the requester by the value of the claim of `requester_claim`, so the claim must name one person only: the user cannot change it, nobody can register with it, and the server never gives it to another person. For the claim `email` of Keycloak:

- Let only the admin edit the attribute: in Realm settings, User profile, set Who can edit of `email` to Admin only (`username` too), as the [attribute permissions](https://www.keycloak.org/docs/latest/server_admin/index.html#managing-attributes) say. The default profile lets the user edit the email address. Check it in the account console as a user.
- Turn User registration off ([Login tab](https://www.keycloak.org/docs/latest/server_admin/index.html#proc-enabling-user-registration_server_administration_guide)); it is off by default. Create the users, and verify their address, yourself.
- A claim that the user can change, such as the `preferred_username` of a server that lets the user edit it, is not safe: do not use it.

The realm of the checks sets `email` to edit by the admin only, `registrationAllowed` false and `editUsernameAllowed` false.

### One client for each agent program

Register each agent program once, as a client of its own, and list its client ID in `client_ids`. Use a public client with PKCE (S256) and the standard flow, and keep the direct access (password) grant off. This is where the realm of the checks differs from a host: its two clients allow the password grant, because the run has no browser.

A client ID metadata document gives an agent program a stable `https` client ID, which `client_ids` can list. It is [experimental at Keycloak](https://www.keycloak.org/securing-apps/mcp-authz-server#_client_registration); the realm of the checks does not use it.

An agent program that registers itself by dynamic client registration gets a new client ID at each registration, which `client_ids` does not list, so the gate refuses its tokens: the gate lets in only the clients that the host chose. MCP keeps this option only for backward compatibility ([Dynamic Client Registration](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization#dynamic-client-registration)). The host registers each agent program once, by hand in the admin console or by one registration of its own, and writes the client ID in `client_ids`; the agent program then uses that client ID and registers nothing.

### A short access token life

The gate accepts a token until its `exp` and asks the server about no revocation, so a long access token life is a long time of access after a cancel. MCP asks for short-lived tokens ([Token Theft](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization#token-theft)).

At Keycloak, the realm default of 5 minutes fits: keep it ([Access Token Lifespan](https://www.keycloak.org/docs/latest/server_admin/index.html#_timeouts)). Check also that no agent program client sets a longer Access Token Lifespan of its own, in the Advanced settings of the client, because [a client value replaces the realm value](https://www.keycloak.org/docs/latest/server_admin/index.html#_client_advanced_settings_oidc). The realm of the checks leaves the realm value at the default and sets none on a client.

### A refresh token that works once, and offline sessions with an end

The agent program is a public client that holds an offline token. This token, not the access token, keeps a stolen session alive, and MCP requires rotation of refresh tokens for public clients ([Token Theft](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization#token-theft)). At Keycloak, in Realm settings, set:

- [Revoke Refresh Token](https://www.keycloak.org/docs/latest/server_admin/index.html#_revoke-refresh-token) (Tokens tab) on: a refresh token then works once ([rotation](https://www.keycloak.org/docs/latest/server_admin/index.html#_refresh_token_rotation)).
- [Offline Session Max Limited](https://www.keycloak.org/docs/latest/server_admin/index.html#_offline-session-max-limited) (Sessions tab) on: an offline session then ends at [Offline Session Max](https://www.keycloak.org/docs/latest/server_admin/index.html#_offline-session-max), 60 days by default.

Both are off by default and apply to the whole realm. The realm of the checks turns both on (`revokeRefreshToken`, `offlineSessionMaxLifespanEnabled`) and keeps the default for Offline Session Max.

### The right to offline tokens

A stock MCP client also asks for the scope `offline_access` when the server lists it, and Keycloak refuses the token step for a user that has no right to offline tokens. The user needs the realm role `offline_access`, which the default roles of a new realm hold, and the client needs the `offline_access` client scope as an optional scope, which Keycloak sets by default ([Offline access](https://www.keycloak.org/docs/latest/server_admin/index.html#offline-access)). Keep both, or give them back to the users of the agent programs. The realm of the checks does not set them: it relies on these Keycloak defaults.

## What to set at the gate and around it

### The reverse proxy with TLS in front of the gate

The gate serves plain HTTP, so a proxy gives TLS. Set the proxy as the section [Agents on other machines](gate-and-agent.md#agents-on-other-machines) says: it holds the settings of the proxy, the hybrid key exchange and the check of the group, and this page repeats none of them. The agent programs use the public `https` URL of the gate through the proxy, which is `resource_url` below.

### The values of a production gate

In the config file of the gate, set `allowed_hosts` at the top with the host name that the proxy forwards in the Host header, and the table `[sign_in]`:

```toml
allowed_hosts = ["gate.example"]

[sign_in]
issuer = "https://idp.example:8443/realms/gate-check"
jwks_url = "https://idp.example:8443/realms/gate-check/protocol/openid-connect/certs"
audience = "https://gate.example/mcp"
resource_url = "https://gate.example/mcp"
requester_claim = "email"
client_ids = ["agent-program"]
```

These are the values of the [config of the checks](https://github.com/tryph0n/django-reststroke/blob/main/docker/idp-https/gate.toml), with one difference: the run fetches the keys at `localhost`, because its machine has no entry for `idp.example` and the certificate covers `localhost`. The keys:

- `issuer` and `jwks_url`: those of the authorization server of the host. `issuer` must equal the `iss` of the tokens exactly, so use the `https` host name that Keycloak writes in `iss` (see its host name option above). The keys can be fetched at another name that the certificate covers.
- `audience`: the gate URL that the audience mapper puts in `aud`. `resource_url`: the public `https` URL of the gate through the proxy, ending with `/mcp`.
- `client_ids`: the client of each agent program, as registered once at the server.
- No `allow_plain_http`: the gate then refuses an `http` URL at start.

### How the gate trusts a private authority

When the certificate of the authorization server comes from a private authority, the gate must trust that authority to fetch the signing keys. The check of the token (`JWTVerifier` of FastMCP) opens a new HTTP client for each fetch with its default trust, and the gate gives it no client of its own. That trust reads the environment variable `SSL_CERT_FILE` (a file of trusted authorities), else `SSL_CERT_DIR`, else the system store of the machine ([httpx2 `default_ssl_context`](https://github.com/pydantic/httpx2/blob/v2.16.0/src/httpcore2/httpcore2/_ssl.py#L20-L40)). The checks of reststroke run it with `SSL_CERT_FILE`; they do not run `SSL_CERT_DIR` or the system store.

`SSL_CERT_FILE` replaces the system store, it does not add to it: when a tool server of the gate uses a certificate of a public authority, the file holds the public authorities too. The link to reststroke does not take these variables as a setting of the gate, and its trust depends on the httpx2 version: 2.16.0, the version of the lock file, trusts the system store of the machine only; 2.5.0, the oldest version allowed, reads the variables too on Linux, because there its system store goes through OpenSSL, which reads them. So when the certificate of reststroke comes from a private authority, put that authority in the system store of the machine and, when one of the variables is set, in its file or folder too.

This fetch needs HTTPS but not the hybrid key exchange, because the signing keys are public.

A gate that does not trust the authority gives 401 to each request and writes a WARNING `keys_fetch_failed`. To alert on this event or on `plain_http`, put the event code in the log format ([step 13](gate-and-agent.md#13-send-the-logs-to-a-tool-of-the-host)).

### Agent programs that the server does not know

An agent program that registers itself gets tokens that the gate refuses (see "One client for each agent program"). A host that cannot register each agent program by hand can put an OAuth proxy in front of the server. reststroke does not run one: no host needs it yet, and it changes the meaning of `client_ids`. An example is the `clientId` setting of the [MCP authentication of agentgateway](https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/authentication/mcp-authn/): it answers each registration request with one client that the host registers once at its server. Its costs for the gate:

- It runs only on an MCP backend.
- It removes the token that it checked, so a `passthrough` [backend authentication](https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/backend-authn/key/#pass-through-client-credentials) must send it on. The documentation shows `passthrough` after a JWT policy, not after this one: test it before you rely on it.
- All agent programs share one client ID, so `client_ids` no longer limits the tokens to one client for each agent program.
- The gateway, not the gate, serves the protected resource metadata, with itself as the authorization server.

### When a person or an agent program must lose access at once

The gate accepts an access token until its `exp` and asks the server about no revocation, so a cancel at the server alone takes effect when the token expires. reststroke cuts access at once on its side:

- A person: deactivate their account in reststroke, or remove them from the list of the agent ([step 7](gate-and-agent.md#7-set-the-requesters-of-the-agent)). reststroke then refuses their calls at the arrival, and again before a waiting call runs, whatever their token. Then disable the user at Keycloak, which stops each refresh, and revoke their offline tokens (the Consents tab of the user, see [Offline access](https://www.keycloak.org/docs/latest/server_admin/index.html#offline-access)), so that they stay dead if the user is enabled again.
- An agent program: stop or disable the agent ([step 8](gate-and-agent.md#8-disable-an-agent)).
- A sign-out at Keycloak does not end the access tokens already given: they end at their `exp` ([Signing out all active sessions](https://www.keycloak.org/docs/latest/server_admin/index.html#signing-out-all-active-sessions)). Keep their life short (see "A short access token life").
