# ADR-007: In sign-in mode, the gate takes the requester from the token of the end user

| Field | Value |
| --- | --- |
| Status | Accepted |
| Date | 2026-12-08 |
| Issue | #378 (T6.52.9, docs of the sign-in mode), on the decisions of #368 (T6.52, the end user signs in at the gate) |
| The facts are on | [The config file of the gate](../reference/gate-config.md#the-sign-in-mode), [Run the gate and add an agent](../how-to/gate-and-agent.md#12-connect-an-authorization-server) and [Security model](../explanation/security-model.md#sign-in-mode) |

In short:

- The table `[sign_in]` of the gate config [turns the mode on for the whole gate](#the-mode).
- [The token goes in the header, and the agent key in the `_meta`](#where-the-token-and-the-key-go).
- The gate [checks the token on each request](#the-claims-that-the-gate-checks), and [takes the requester from it](#the-requester).
- [A waiting call is bound to the key and to the user](#the-handle), and [the token goes to no one](#no-token-passed-on).
- [Plain HTTP is for one machine](#plain-http-for-one-machine).

## Context

In {term}`key mode`, the {term}`agent program` names the {term}`requester` of each call, and no token proves that this person asked for it. Whoever holds an {term}`agent key` can make calls for any requester of the list of the agent ([Security model](../explanation/security-model.md#the-requester)).

In {term}`sign-in mode`, the end user signs in at an {term}`authorization server`, and the agent program sends the {term}`token` of the user to the {term}`gate`. The gate takes the requester from it, as the resource server of {term}`MCP` 2025-11-25, Authorization. [ADR-004](004-gate-interface.md) gives the rest of the interface; this ADR gives only what sign-in mode changes.

## Decision

### The mode

- Sign-in is a setting of the whole gate: the optional table `[sign_in]` of the gate config (`GateConfig.sign_in`). Without it, the gate works with the agent key only, as before.
- A missing required key, a bad value or [a name that the gate does not know](../reference/gate-config.md#the-names-that-the-gate-knows) stops the start with `gate not started: config: ...`.
- The start line names the mode: `in key mode` or `in sign-in mode`.
- In sign-in mode, `http_middleware` leaves out the check of the agent key at the header. `build_gate` gives FastMCP the auth provider of the token check.

Why:

- The header `Authorization` carries either the token of the user or the agent key of ADR-004, not both.
- No safe default exists for an issuer or an audience.
- Without the check of the names, a misspelt `[sign_in]` would start the gate in key mode, which would show only at the first refusal.

### Where the token and the key go

- The agent program sends the token in `Authorization: Bearer <token>` on each HTTP request, `tools/list` and the {term}`come back` included.
- It sends its agent key in the `_meta` of each `tools/call` and of each come back, as in ADR-004. reststroke finds the agent by the hash of the key.
- reststroke is not asked about the key at the header. So the {term}`arrival`, not [the refusal of key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode), refuses a call of a disabled agent or of a key past its end date.

Why:

- MCP requires it: "authorization MUST be included in every HTTP request from client to server".
- The key tells reststroke which agent program calls. The token says who the person is, not which agent.
- The key was already sent in the `_meta` of each call (owner, 2026-12-04).

### The claims that the gate checks

On each HTTP request, `SignInVerifier` passes a token only when each of these checks holds:

| What | The check |
| --- | --- |
| The signature | A key of `jwks_url`, with the algorithm `RS256` only |
| `iss` and `aud` | `iss` equals `issuer`, and `aud` holds `audience`. Both are given, because the library skips an empty one |
| `exp` and `nbf` | `exp` is present and not past, and `nbf` is not ahead, with 30 s of clock skew |
| `sub` and the claim `requester_claim` | Both are non-empty strings |
| `client_id`, else `azp` | It is in `client_ids` |

- Each other request gets HTTP 401 with `WWW-Authenticate: Bearer` and the address of the metadata below. It reaches no MCP session and no {term}`tool server`.
- A request also gets 401 when the gate cannot fetch the signing keys, which it tries at most once each 30 s. The gate logs the reason, which the library logs at DEBUG only.
- The gate serves the protected resource metadata (RFC 9728): `resource` is `resource_url`, and `authorization_servers` is `[issuer]`.

Why:

- The token does not choose how the gate checks it (RFC 8725): one algorithm, fixed by the gate.
- MCP requires the audience check, so the gate refuses an empty `audience` at load.
- The check of the client ID stops a token that another app got for the same user. The gate reads the claim itself, because the library falls back to `sub`.
- Each refusal {term}`fails closed <fail closed>`: a check that lets a request pass on an error protects nothing.
- No log line, error or answer holds a token: whoever reads a token acts as the user until it expires (MCP, "Token Theft").

### The requester

- The gate takes `requester` from the claim `requester_claim`, sets `requester_proven: true` in the arrival body, and ignores the `requester` of the `_meta` (`GateMiddleware.on_call_tool`).
- No value of the `_meta` sets the proof. reststroke stores it on the call ([The arrival](../reference/gate-interface.md#the-arrival)), and the screens show it.
- A call or a come back with no checked token gets `no_answer`, before any arrival and any {term}`handle`.

Why:

- An agent program that follows a hidden instruction can name another person, so the requester comes only from the token.
- reststroke finds a person by user name, so the claim holds the user name, which [the user must not be able to change](../how-to/sign-in-production.md#one-person-for-each-value-of-requester_claim).

### The list of the agent

A proven requester outside the list of the agent ([ADR-004](004-gate-interface.md#the-identity-of-the-agent)) gets the stored refusal `requester_not_allowed`, and the gate gets `not_allowed`.

Why:

- The list says for whom an agent may act, and a sign-in says only who the person is.

### The handle

- The gate keeps no waiting call. The owner digest in the handle covers the hash of the agent key and the pair `iss` and `sub` of the token ([ADR-004](004-gate-interface.md#the-handle-of-the-gate)).
- A come back with the key of the call and another user gets `unknown_handle`, before the check of the {term}`deadline`, and changes nothing.
- A token that the agent program refreshed, with the same pair, gets the call.

Why:

- All the users of one agent program share its agent key, so the key alone does not say who may take a call.
- Another user must learn nothing about the call, not even that its deadline passed. So the answer is the one for a handle that does not open.

### No token passed on

The gate sends the token to no tool server and to no route of reststroke. A tool server gets the {term}`tool key`, the requester and the {term}`stable identifier` of the call ([ADR-004](004-gate-interface.md#the-forward)). reststroke gets the {term}`gate key` and a body of fixed fields.

Why:

- MCP forbids it: "The MCP server MUST NOT pass through the token it received from the MCP client."

### Plain HTTP, for one machine

- The gate refuses at start an `http` URL among `issuer`, `jwks_url` and `resource_url`, unless `[sign_in]` sets `allow_plain_http = true`. Each `http` URL then writes one WARNING at start ([The sign-in URLs](../reference/gate-config.md#the-sign-in-urls)).
- [`resource_url`](../reference/gate-config.md#resource_url) ends with `/mcp`, so a gate that a proxy serves at another path cannot use the mode.
- The production setup is in [Set up the sign-in mode for production](../how-to/sign-in-production.md).

Why:

- MCP requires HTTPS for the authorization server. Plain HTTP is safe only when no other machine can read the link, as on one machine with no public address.
- Whoever changes the answer of `jwks_url` on the link can sign a token that the gate accepts. An `http` `resource_url` sends the token in clear.
- The gate gives `resource_url` as `resource`, and a client refuses metadata whose `resource` differs from the URL that it used (RFC 9728).

### The scopes

- The key [`scopes`](../reference/gate-config.md#scopes) is a non-empty list of scope tokens, `["openid"]` by default, that the gate publishes as `scopes_supported`.
- An empty list or a bad token stops the start (owner decision, 2026-12-08).

Why:

- RFC 9728 (section 3.2) omits an empty `scopes_supported`. The MCP client SDK 2.3.0 then asks for the scope `" offline_access"`, with a blank, which the authorization server refuses.
- `openid` fits OpenID Connect servers such as Keycloak.

## Options not chosen

| Option | Why not |
| --- | --- |
| The token and the agent key, both in the header `Authorization` | The header carries one of them, and the key was already in the `_meta` of each call. |
| The requester of the `_meta`, as in key mode | An agent program that follows a hidden instruction can name another person. |
| A handle bound to the token | The program refreshes its token while a call waits, up to its deadline (a day by default, [`RESTSTROKE_DEADLINE_SECONDS`](../reference/settings.md#reststroke_deadline_seconds)). |
| One fixed scope, `openid` | Another authorization server, for example Microsoft Entra, needs its own scope. |
| A setting for the path of `resource_url` | Not needed yet. It can be added later without breaking any config. |

## Consequences

- A {term}`host` that turns the mode on asks the team of its authorization server for [the items of step 12](../how-to/gate-and-agent.md#12-connect-an-authorization-server). Its agent programs send the token in the header.
- A token proves that a person signed in, and that the agent program holds a token for the gate. It does not prove that this person asked for this call: [the agent program chooses the calls](../explanation/security-model.md#the-requester).
- The other limits of the mode are in the [Security model](../explanation/security-model.md#sign-in-mode): no revocation check, [the authorization server down](../explanation/security-model.md#the-authorization-server-down), a removed signing key and plain HTTP.
- A restart of the gate keeps the handles when the gate reads the same {term}`handle secret`, as in ADR-004. So the users come back with the same handle.
- The agent key must still be made and kept, and `requester` in the `_meta` is not required.

## Evidence

:::{dropdown} The code, the tests, the runs and the sources
- Code: `src/reststroke/gate/config.py` (`SignInConfig`, `_sign_in`), `src/reststroke/gate/sign_in.py` (`SignInVerifier`, `signed_in`, `sign_in_provider`), `src/reststroke/gate/agent_key.py` (`http_middleware`), `src/reststroke/gate/server.py` (`GateMiddleware`, `reststroke_answer`), `src/reststroke/gate/handle.py` (`owner_digest`), `src/reststroke/calls/arrivals.py` (`requester_proven`).
- Tests: `tests/gate/test_gate_sign_in.py` (each refused token, the failed fetch of the keys, the metadata), `tests/gate/test_gate_sign_in_identity.py` (the requester from the token, the handle bound to the user), `tests/test_gate_config.py` (the table, `scopes`, `resource_url`), `tests/test_requester_proof.py` (the proof on the call and the screens).
- Runs: `scripts/demo_sign_in.sh` and the CI job "Demo sign-in mode" (a token with a user that has an account, one with a user that has none, and no token); `docker/idp-https/check.sh` and the CI job "Sign-in mode over HTTPS" (the gate with `https` URLs behind a TLS proxy, against Keycloak in production mode: the listed client, another client, no token, the metadata, and the keys of a server that the gate does not trust).
- Issues: #368, #369, #370, #371, #372, #373, #374, #378, #380, #438.
- Sources:
  - MCP 2025-11-25, Authorization: https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization
  - RFC 9728, OAuth 2.0 Protected Resource Metadata: https://www.rfc-editor.org/rfc/rfc9728
  - RFC 8725, JSON Web Token Best Current Practices: https://www.rfc-editor.org/rfc/rfc8725
  - RFC 6749, section 3.3 (scope): https://www.rfc-editor.org/rfc/rfc6749#section-3.3
:::
