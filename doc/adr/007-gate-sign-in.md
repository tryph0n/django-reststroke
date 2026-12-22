# ADR-007: Sign-in of the end user at the gate

- **Status:** accepted
- **Date:** 2026-12-08
- **Issue:** #378 (T6.52.9, docs of the sign-in mode), on the decisions of #368 (T6.52, the end user signs in at the gate)

## Summary

- A mode of the whole gate: the table `[sign_in]` of the gate config turns it on for every request ("The mode").
- The token of the user goes in the header `Authorization: Bearer`, the agent key stays in the `_meta` ("Where the token and the key go").
- The gate checks the token on each HTTP request: signature, issuer, audience, expiry, subject, user name claim and client ID ("The claims that the gate checks").
- The requester comes from the token, not from the agent ("The requester").
- The list of requesters of the agent still applies ("The list of the agent").
- A waiting call is bound to the agent key and to the pair `iss` and `sub` ("The handle").
- The gate passes the token to no tool server and to no route of reststroke ("No token passed on").
- The gate refuses a plain `http` URL unless `allow_plain_http = true`, which is for one machine; the production setup is a how-to page ("Plain HTTP, for one machine").
- The scopes that the gate publishes are a setting, `["openid"]` by default ("The scopes").

Words of this ADR:

- **Authorization server:** the server where the end user signs in and that signs the tokens (Keycloak in the demo).
- **Token:** the access token of the user, a JWT that the authorization server signed.
- **Agent program:** the program that speaks MCP to the gate for one agent, and that holds the token and the agent key.

## Context

Before this ADR, the agent names the requester of each call, and no token proves that this person asked for it: whoever holds an agent key can make calls for any requester of the list of the agent ([Security model](../explanation/security-model.md), "The requester"). In sign-in mode, the end user signs in at an authorization server, the agent program sends the token of the user to the gate, and the gate takes the requester from the token. The gate then acts as the resource server of MCP 2025-11-25, Authorization. ADR-004 gives the rest of the interface between the gate and reststroke; this ADR gives only what sign-in mode changes.

## Decision

### The mode

- Sign-in is a setting of the whole gate: the optional table `[sign_in]` of the gate config (`GateConfig.sign_in`, `src/reststroke/gate/config.py`). Without the table, the gate works with the agent key only, as before. With it, each key is required, and a bad value stops the start with `gate not started: config: ...`. So does a name that the gate does not know, at the top of the file or inside `[sign_in]` (`config: unknown table or key 'signin'`, #452): the table is optional, so without this check a misspelt `[sign_in]` would start the gate in key mode and show only at the first refusal. The start line names the mode (`in key mode` or `in sign-in mode`).
- When the table is present, `http_middleware` (`src/reststroke/gate/agent_key.py`) leaves out the check of the agent key at the header, and `build_gate` gives FastMCP the auth provider of the token check.
- Reasons:
  - The header `Authorization` carries either the token of the user or the agent key of ADR-004 (#356), not both (#368).
  - No safe default exists for an issuer or an audience, so a missing key stops the start.

### Where the token and the key go

- The agent program sends the token in `Authorization: Bearer <token>` on each HTTP request, `tools/list` and the come back included, as MCP requires ("authorization MUST be included in every HTTP request from client to server").
- The agent program sends its agent key in the `_meta` of each `tools/call` and of each come back, as ADR-004 says. The gate passes it to reststroke, which finds the agent by the hash of the key.
- Reasons:
  - The key tells reststroke which agent program calls, and reststroke keeps only its SHA-256 hash. The token says who the person is, not which agent.
  - The key is already sent in the `_meta` of each call today (owner, 2026-12-04, trust question Q1 of T6.52).
- In this mode reststroke is not asked about the agent key at the header (`POST agents/check/` is not called). A call of a disabled agent, for a requester in its list, is therefore refused at the arrival with the stored refusal `agent_disabled`, not at the gate with [the refusal of key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode); a requester outside the list or with no account gets what ADR-004 says ("The identity of the agent"), as for any disabled agent.

### The claims that the gate checks

- On each HTTP request, `SignInVerifier` (`src/reststroke/gate/sign_in.py`) passes a token only when all these hold:
  - the signature, with a key of `jwks_url`, and the algorithm `RS256` only;
  - `iss` equal to `issuer`, and `aud` holding `audience`; both are given, because the library skips an empty one;
  - `exp` present and not past, and `nbf` not ahead (30 s of clock skew);
  - `sub` and the claim `requester_claim` are non-empty strings;
  - the claim `client_id`, else `azp`, is in `client_ids`.
- Each other request gets HTTP 401 with `WWW-Authenticate: Bearer` and the address of the protected resource metadata, and reaches no MCP session and no tool server. When the gate cannot fetch the signing keys, the request gets 401 too.
- The gate serves the protected resource metadata (RFC 9728), with `resource` equal to `resource_url` and `authorization_servers` equal to `[issuer]`.
- Reasons:
  - The token does not choose how the gate checks it (RFC 8725): one algorithm, fixed by the gate.
  - MCP requires the audience check, and the library skips an empty audience, so the gate refuses an empty `audience` at load.
  - The check of the client ID is for a token that another app got for the same user. The gate reads it from the claims, because the library falls back to `sub` when `client_id` is absent.
  - Each refusal fails closed. A check that lets a request pass on an error protects nothing.
  - No log line, error or answer holds a token: whoever reads a token acts as the user until it expires (MCP, "Token Theft").

### The requester

- The requester comes from the claim `requester_claim` of the checked token. The gate sets `requester` and `requester_proven: true` in the arrival body, and ignores the `requester` of the `_meta` (`GateMiddleware.on_call_tool`, `src/reststroke/gate/server.py`). No value of the `_meta` sets `requester_proven`. reststroke stores the proof on the call ("proven by a sign-in", against "named by the agent", [The arrival](../reference/gate-interface.md#the-arrival)), and the screens show it.
- A call or a come back with no checked token is refused with `no_answer`, before any arrival and any handle.
- Reasons:
  - The requester comes only from the token: an agent program that follows a hidden instruction can name another person (#374).
  - reststroke finds a person by user name ([The arrival](../reference/gate-interface.md#the-arrival)), so the claim holds the user name, and the authorization server must not let the user change it (#378).

### The list of the agent

- The list of the requesters of the agent (ADR-004, "The identity of the agent") still applies to a signed-in requester: a proven requester that is outside the list gets the stored refusal `requester_not_allowed`, and the gate gets `not_allowed`.
- Reason: the list says for whom an agent may act, and a sign-in says only who the person is (#368).

### The handle

- The gate keeps no waiting call: the handle of a call holds the owner digest, a digest of the hash of the agent key and of the pair `iss` and `sub` of the token (`owner_digest`, `src/reststroke/gate/handle.py`; [ADR-004](004-gate-interface.md), "The handle of the gate"). A come back with the key of the call and another user gets `unknown_handle`, and changes nothing. The check comes before the check of the deadline, so another user learns nothing, not even that the deadline has passed.
- A token that the agent program refreshed, with the same pair, gets the call.
- Reasons:
  - All the users of one agent program share its agent key, so the key alone does not say who may take a call.
  - The digest holds the pair, not the token, because a call can wait up to the deadline, a day by default (`RESTSTROKE_DEADLINE_SECONDS`), and the program refreshes its token meanwhile.
  - Another user must learn nothing about the call, so the answer is the one for a handle that does not open.

### No token passed on

- The gate sends the token to no tool server and to no route of reststroke. A tool server gets the tool key, the requester that reststroke recorded and the stable identifier of the call, as in ADR-004, "The forward"; reststroke gets the key of the gate and a body built from fixed fields.
- Reason: MCP forbids it: "The MCP server MUST NOT pass through the token it received from the MCP client."

### Plain HTTP, for one machine

- The gate refuses at start an `http` URL among `issuer`, `jwks_url` and `resource_url`, unless the table `[sign_in]` sets `allow_plain_http = true` (a TOML boolean, false when missing). With the key, each `http` URL writes one WARNING at start.
- The production setup (HTTPS, the settings of the authorization server, client registration, the hybrid key exchange, the end of an access) is in [Set up the sign-in mode for production](../how-to/sign-in-production.md).
- Reason: MCP requires HTTPS for the authorization server, and plain HTTP is safe only when no other machine can read the link. The answer of `jwks_url` decides which tokens pass, so whoever changes it on the link can sign a token that the gate accepts; an `http` `resource_url` sends the token of the user in clear. A setup on one machine has no public address, so it sets the key.
- `resource_url` must end with `/mcp` (#438), because the gate gives it as `resource` and a client refuses metadata whose `resource` differs from the URL that it used (RFC 9728). A gate that a proxy serves at another path cannot use the mode. A setting for the path can be added later without breaking any config.

### The scopes

- The `[sign_in]` key `scopes` is a non-empty list of scope tokens, `["openid"]` by default. The gate publishes it as `scopes_supported` in its protected resource metadata. An empty list or a bad token stops the start (owner decision, 2026-12-08).
- Reasons:
  - With an empty `scopes_supported`, RFC 9728 (section 3.2) omits the parameter, and the MCP client SDK 2.3.0 reads that as an empty selection and appends `offline_access`: the request asks for the scope `" offline_access"`, with a blank, and the authorization server refuses it. A list that holds a scope avoids it.
  - `openid` fits OpenID Connect servers such as Keycloak. Another authorization server, for example Microsoft Entra, needs its own scope, so a fixed value would need a code change.

## Reasons

- **What the token proves.** That a person signed in at the authorization server and that the agent program holds a token for the gate. It does not prove that this person asked for this call: the agent program chooses the calls and their arguments. See [Security model](../explanation/security-model.md), "The requester".
- **The cache of the keys is the library's.** The gate adds no cache of its own. It logs the reason of a failed fetch, because the library logs it at DEBUG only. The limits that the cache gives are in the [Security model](../explanation/security-model.md).

## Consequences

- A host that turns the mode on asks the team of its authorization server for the items in [Run the gate and add an agent](../how-to/gate-and-agent.md), step 12, and changes its agent programs so that they send the token in the header.
- The limits of the mode (no revocation check, the authorization server down, a removed signing key, plain HTTP) are in the [Security model](../explanation/security-model.md).
- A restart of the gate keeps the handles when the gate reads the same handle secret, as in ADR-004, so the users come back with the same handle.
- The agent key must still be made and kept, and `requester` in the `_meta` is not required.

## Evidence

- Code: `src/reststroke/gate/config.py` (`SignInConfig`, `_sign_in`), `src/reststroke/gate/sign_in.py` (`SignInVerifier`, `signed_in`, `sign_in_provider`), `src/reststroke/gate/agent_key.py` (`http_middleware`), `src/reststroke/gate/server.py` (`GateMiddleware`, `reststroke_answer`), `src/reststroke/gate/handle.py` (`owner_digest`), `src/reststroke/calls/arrivals.py` (`requester_proven`).
- Tests: `tests/gate/test_gate_sign_in.py` (each refused token, the failed fetch of the keys, the metadata), `tests/gate/test_gate_sign_in_identity.py` (the requester from the token, the handle bound to the user), `tests/test_gate_config.py` (the table, `scopes`, `resource_url`), `tests/test_requester_proof.py` (the proof on the call and the screens).
- Runs: `scripts/demo_sign_in.sh` and the CI job "Demo sign-in mode" (a token with a user that has an account, one with a user that has none, and no token); `docker/idp-https/check.sh` and the CI job "Sign-in mode over HTTPS" (the gate with `https` URLs behind a TLS proxy, against Keycloak in production mode: the listed client, another client, no token, the metadata, and the keys of a server that the gate does not trust).
- Issues: #368, #369, #370, #371, #372, #373, #374, #378, #380, #438.
- Sources:
  - MCP 2025-11-25, Authorization: https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization
  - RFC 9728, OAuth 2.0 Protected Resource Metadata: https://www.rfc-editor.org/rfc/rfc9728
  - RFC 8725, JSON Web Token Best Current Practices: https://www.rfc-editor.org/rfc/rfc8725
  - RFC 6749, section 3.3 (scope): https://www.rfc-editor.org/rfc/rfc6749#section-3.3
