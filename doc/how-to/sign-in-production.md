# Set up the sign-in mode for production

This page sets the {term}`authorization server`, the gate and the proxy for the {term}`sign-in mode` of [step 12 of the gate guide](gate-and-agent.md#12-connect-an-authorization-server) in production. It covers only Keycloak, at version 26.8.2, the version that [`docker/idp-https/compose.yaml`](https://github.com/tryph0n/django-reststroke/blob/main/docker/idp-https/compose.yaml) runs in the CI job "Sign-in mode over HTTPS".

## The two proofs of a call

In sign-in mode, a call carries two proofs. Each one travels in its own place, and a different part checks it.

```{figure} ../diagrams/sign-in-proofs.drawio.png
:width: 100%
:alt: Flow of a request: the gate checks the token of the user, and reststroke checks the agent key that the gate passes on.

The two proofs, 1 and 2. A dashed arrow is an answer of the authorization server: the token for the agent program, the signing keys for the gate.
```

1. **The {term}`token` says who the user is.** The {term}`agent program` sends it in the header `Authorization` of each HTTP request. The gate checks it with the signing keys of the authorization server, and passes it on to no one.
2. **The {term}`agent key` says which agent calls.** The agent program sends it in the `_meta` of each call and of each {term}`come back`. The gate passes it on with a new call, and reststroke checks it. At a come back, the gate itself checks that it is the key of the call.

The two are easy to confuse, because in {term}`key mode` the header holds the agent key too.

## Checklist

Each row is a setting that the gate needs, where to set it at Keycloak, and whether [`realm.json`](https://github.com/tryph0n/django-reststroke/blob/main/docker/idp-https/realm.json), the realm of that job, sets it:

| The gate needs | At Keycloak | In `realm.json` | Section |
| --- | --- | --- | --- |
| HTTPS with the hybrid key exchange on each endpoint | A proxy with TLS in front of Keycloak, in re-encrypt or edge mode | Differs: Keycloak serves TLS itself, with no proxy, so it gives `x25519`; `sslRequired` is `all` | [Endpoints](#each-endpoint-over-https-with-the-hybrid-key-exchange) |
| An `iss` equal to `issuer` | The host name option: the public `https` name | Not in the realm: `KC_HOSTNAME` of `compose.yaml` sets it | [Endpoints](#each-endpoint-over-https-with-the-hybrid-key-exchange) |
| The gate URL in `aud` | An Audience mapper on each agent program client | Yes: the mapper `gate-audience` on both clients | [Audience](#the-gate-url-in-aud) |
| A claim that the user cannot change | User profile: Who can edit of `email` and `username` is Admin only | Yes, and `editUsernameAllowed` is false | [Requester](#one-person-for-each-value-of-requester_claim) |
| No user who registers alone | Login tab: User registration off, the default | Yes: `registrationAllowed` is false, and the user `alice` has `emailVerified` true | [Requester](#one-person-for-each-value-of-requester_claim) |
| One client for each agent program | A public client with PKCE (S256), the standard flow and no direct access grant | Differs: both clients allow the password grant, because the run has no browser | [Clients](#one-client-for-each-agent-program) |
| A short access token life | Access Token Lifespan of 5 minutes, the realm default, and none longer on a client | Yes: the default, and no value on a client | [Token life](#a-short-access-token-life) |
| A refresh token that works once | Tokens tab: Revoke Refresh Token on | Yes: `revokeRefreshToken` is true, with `refreshTokenMaxReuse` 0 | [Refresh](#a-refresh-token-that-works-once-and-offline-sessions-with-an-end) |
| Offline sessions with an end | Sessions tab: Offline Session Max Limited on | Yes: `offlineSessionMaxLifespanEnabled` is true, with the default Offline Session Max | [Refresh](#a-refresh-token-that-works-once-and-offline-sessions-with-an-end) |
| The right to offline tokens | The realm role and the client scope `offline_access`, both Keycloak defaults | Not set: the realm keeps these defaults | [Offline tokens](#the-right-to-offline-tokens) |

The links go to the Keycloak documentation of the latest version; the text was read on 26.8.2 and 26.8.4.

## What the authorization server must give the gate

### Each endpoint over HTTPS, with the hybrid key exchange

1. Set the host name of Keycloak to its public `https` name ([hostname option](https://www.keycloak.org/server/hostname#_the_importance_of_setting_the_hostname_option)). Keycloak writes it in `iss`, which must equal `issuer` of the gate exactly, and an explicit name also stops a fraudulent issuer.
2. Check the key exchange group of Keycloak with the script of [Run the gate across machines](gate-on-other-machines.md#check-that-it-works).
3. When the check shows `x25519`, end TLS at a proxy that offers `X25519MLKEM768` in front of Keycloak. Set Keycloak for that proxy in [re-encrypt or edge termination](https://www.keycloak.org/server/reverseproxy#_tls_termination_modes), not passthrough: with passthrough, Keycloak still ends the TLS, and the group stays `x25519`.

MCP requires HTTPS for each endpoint of the authorization server ([Communication Security](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization#communication-security)). The browser of the user and the agent program connect to the server directly. Whoever records this traffic and later breaks the key exchange reads the password (if any), the authorization code and the tokens.

:::{dropdown} Why a Keycloak that serves TLS itself gives `x25519`
The Keycloak image runs on Java 21 ([Dockerfile](https://github.com/keycloak/keycloak/blob/26.8.2/quarkus/container/Dockerfile#L20)), and Java offers the hybrid group only from Java 27 ([JEP 527](https://openjdk.org/jeps/527)).

The Keycloak of `docker/idp-https` gives `x25519` too. Its run serves TLS from Keycloak itself, with no proxy, because it does not check the key exchange group of a server.
:::

### The gate URL in `aud`

At Keycloak, add an [Audience mapper](https://www.keycloak.org/securing-apps/mcp-authz-server#_without_resource_indicators_for_oauth_2_0) to each agent program client, or to a client scope that it uses. Set Included Custom Audience to the gate URL (`audience`), and turn Add to access token on.

A token for the gate must hold the value of `audience` in `aud`. Keycloak reads the `resource` parameter that the client sends only with resource indicators, an experimental feature ([Token audience binding](https://www.keycloak.org/securing-apps/mcp-authz-server#_token_audience_binding_and_validation)). The mapper gives the same `aud` whatever the client sends.

### One person for each value of `requester_claim`

For the claim `email` of Keycloak:

1. In Realm settings, User profile, set Who can edit of `email` to Admin only, and of `username` too ([attribute permissions](https://www.keycloak.org/docs/latest/server_admin/index.html#managing-attributes)). The default profile lets the user edit the email address, so check it in the account console as a user.
2. Turn User registration off ([Login tab](https://www.keycloak.org/docs/latest/server_admin/index.html#proc-enabling-user-registration_server_administration_guide)); it is off by default.
3. Create the users, and verify their address, yourself.

reststroke finds the {term}`requester` by the value of the claim of `requester_claim`. So the claim must name one person only: the user cannot change it, nobody registers with it, and the server never gives it to another.

:::{warning}
A claim that the user can change is not safe: do not use it. An example is the `preferred_username` of a server that lets the user edit it.
:::

### One client for each agent program

1. Register each agent program once, as a client of its own: by hand in the admin console, or by one registration of your own.
2. Make it a public client with PKCE (S256) and the standard flow, and keep the direct access (password) grant off.
3. List its client ID in `client_ids`. The agent program then uses that client ID, and registers nothing.

The gate lets in only the clients that the host chose: it refuses a token whose client ID `client_ids` does not list.

:::{dropdown} The client ID metadata document and the dynamic client registration
A client ID metadata document gives an agent program a stable `https` client ID, which `client_ids` can list. It is [experimental at Keycloak](https://www.keycloak.org/securing-apps/mcp-authz-server#_client_registration), and `realm.json` does not use it.

An agent program that registers itself by dynamic client registration gets a new client ID at each registration. `client_ids` does not list it, so the gate refuses its tokens. MCP keeps this option only for backward compatibility ([Dynamic Client Registration](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization#dynamic-client-registration)).
:::

:::{dropdown} Agent programs that the server does not know
A host that cannot register each agent program by hand can put an OAuth proxy in front of the server. reststroke does not run one: no host needs it yet, and it changes the meaning of `client_ids`.

An example is the `clientId` setting of the [MCP authentication of agentgateway](https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/authentication/mcp-authn/). It answers each registration request with one client that the host registers once at its server. Its costs for the gate:

- It runs only on an MCP backend.
- It removes the token that it checked, so a `passthrough` [backend authentication](https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/backend-authn/key/#pass-through-client-credentials) must send it on. The documentation shows `passthrough` after a JWT policy, not after this one: test it before you rely on it.
- All agent programs share one client ID, so `client_ids` no longer limits the tokens to one client for each agent program.
- The gateway, not the gate, serves the protected resource metadata, with itself as the authorization server.
:::

### A short access token life

1. Keep the realm default of 5 minutes for the [Access Token Lifespan](https://www.keycloak.org/docs/latest/server_admin/index.html#_timeouts).
2. Check that no agent program client sets a longer Access Token Lifespan in its Advanced settings, because [a client value replaces the realm value](https://www.keycloak.org/docs/latest/server_admin/index.html#_client_advanced_settings_oidc).

The gate accepts a token until its `exp` and asks the server about no revocation. So a long access token life is a long time of access after a cancel, and MCP asks for short-lived tokens ([Token Theft](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization#token-theft)).

### A refresh token that works once, and offline sessions with an end

In Realm settings, set:

- [Revoke Refresh Token](https://www.keycloak.org/docs/latest/server_admin/index.html#_revoke-refresh-token) (Tokens tab) on: a refresh token then works once ([rotation](https://www.keycloak.org/docs/latest/server_admin/index.html#_refresh_token_rotation)).
- [Offline Session Max Limited](https://www.keycloak.org/docs/latest/server_admin/index.html#_offline-session-max-limited) (Sessions tab) on: an offline session then ends at [Offline Session Max](https://www.keycloak.org/docs/latest/server_admin/index.html#_offline-session-max), 60 days by default.

Both are off by default, and apply to the whole realm.

The agent program is a public client that holds an offline token. This token, not the access token, keeps a stolen session alive, and MCP requires rotation of refresh tokens for public clients ([Token Theft](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization#token-theft)).

### The right to offline tokens

Keep two Keycloak defaults, or give them back to the users of the agent programs ([Offline access](https://www.keycloak.org/docs/latest/server_admin/index.html#offline-access)):

- The user has the realm role `offline_access`, which the default roles of a new realm hold.
- The client has the `offline_access` client scope as an optional scope, which Keycloak sets by default.

A stock MCP client also asks for the scope `offline_access` when the server lists it. Keycloak refuses the token step for a user that has no right to offline tokens.

## What to set at the gate and around it

### The reverse proxy with TLS in front of the gate

The gate serves plain HTTP: set the proxy with TLS in front of it as [Run the gate across machines](gate-on-other-machines.md) says.

### The values of a production gate

In the config file of the gate, set `allowed_hosts` at the top, and the table `[sign_in]`:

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

[The sign-in mode](../reference/gate-config.md#the-sign-in-mode) gives the rule of each key. For production:

| Key | Value for production | Reason |
| --- | --- | --- |
| `allowed_hosts` | The host name that the proxy forwards in the Host header | The gate answers HTTP 421 to another host |
| `issuer` | The `https` URL of the realm, with the host name that Keycloak writes in `iss` | It must equal the `iss` of the tokens exactly |
| `jwks_url` | The URL of the keys of the realm, at any name that its certificate covers | No claim of the token is compared with it: the gate only fetches the signing keys there |
| `audience` | The gate URL that the audience mapper puts in `aud` | The gate refuses a token for another audience |
| `resource_url` | The public `https` URL of the gate through the proxy, ending with `/mcp` | The agent programs use this URL |
| `requester_claim` | `email`, which only the admin can edit | Each value names one person |
| `client_ids` | The client of each agent program, as registered once at the server | Only these clients open the gate |
| `allow_plain_http` | Not set | The gate then refuses an `http` URL at start |

These are the values of the [config of the checks](https://github.com/tryph0n/django-reststroke/blob/main/docker/idp-https/gate.toml), with one difference. The run fetches the keys at `localhost`, because its machine has no entry for `idp.example`, and the certificate covers `localhost`.

### How the gate trusts a private authority

If a private authority signs the certificate of the authorization server, name it in `SSL_CERT_FILE` or `SSL_CERT_DIR`. [Run the gate across machines, step 4](gate-on-other-machines.md#4-use-https-toward-reststroke-and-the-tool-servers) gives the rules of these variables.

The check of the token (`JWTVerifier` of FastMCP) opens a new HTTP client for each fetch of the signing keys. The gate gives it no client of its own, so the default trust of httpx2 applies ([`default_ssl_context` of 2.16.0](https://github.com/pydantic/httpx2/blob/v2.16.0/src/httpcore2/httpcore2/_ssl.py#L20-L40)). This trust reads the same variables in the same order as the other links.

This fetch needs HTTPS but not the hybrid key exchange, because the signing keys are public. The checks of reststroke run it with `SSL_CERT_FILE`, not with `SSL_CERT_DIR` or the system store.

A gate that does not trust the authority gives 401 to each request, and writes a WARNING `signing_keys_fetch_failed`. To alert on this event or on `plain_http`, put the event code in the log format ([Send the logs](send-the-logs.md#5-optional-add-the-code-of-the-event-to-each-line)).

### When a person or an agent program must lose access at once

A cancel at the server alone takes effect when the access token expires ([A short access token life](#a-short-access-token-life)). So reststroke cuts the access at once on its side:

| Who | In reststroke | At Keycloak |
| --- | --- | --- |
| A person | Deactivate their account, or remove them from the list of the agent ([step 7](gate-and-agent.md#7-set-the-requesters-of-the-agent)) | Disable the user, which stops each refresh, then revoke their offline tokens: the Consents tab of the user ([Offline access](https://www.keycloak.org/docs/latest/server_admin/index.html#offline-access)) |
| An agent program | Stop or disable the agent ([step 8](gate-and-agent.md#8-disable-an-agent)) | None |

After the step in reststroke, it refuses the calls of the person at the {term}`arrival`, and again before a waiting call runs, whatever their token. The revoked offline tokens stay dead if the user is enabled again.

:::{warning}
A sign-out at Keycloak does not end the access tokens already given: they end at their `exp` ([Signing out all active sessions](https://www.keycloak.org/docs/latest/server_admin/index.html#signing-out-all-active-sessions)). Keep their life short.
:::
