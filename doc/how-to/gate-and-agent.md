# Run the gate and add an agent

The gate is the process that holds the tool keys: it reaches the tool servers, and it asks reststroke about each call before it forwards the call. This guide connects a gate to reststroke, then adds an agent whose calls pass through the gate. reststroke must be installed first ([Install in your project](../getting-started/install.md)).

Step 12 is optional: it turns on the sign-in mode, where the end user signs in and the gate takes the requester from the token. In that mode, the gate asks reststroke nothing at the HTTP request, and steps 4 to 6 and 8 to 10 change as they say.

The rules behind each step are in ADR-004, sections ["The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate) and ["The identity of the agent"](../adr/004-gate-interface.md#the-identity-of-the-agent).

## 1. Make the key of the gate

The gate sends its key to reststroke in each request. reststroke answers only a gate whose key it knows; any other client gets `unknown_gate` on each route ([Errors](../reference/gate-interface.md#errors)).

```sh
python manage.py new_gate_key gate.key
```

Output: the hash of the key, 64 hexadecimal digits. The command writes the key to the new file `gate.key`, readable only by its owner, and does not show it.

## 2. Add the hash to the settings

Add the hash to the list `RESTSTROKE_GATE_KEY_HASHES` in the settings of the app:

```python
RESTSTROKE_GATE_KEY_HASHES = [
    "<the hash that new_gate_key printed>",
]
```

reststroke keeps only the hash.

To replace a key without a stop, follow [A leaked gate key](operator-tasks.md#a-leaked-gate-key).

## 3. Write the config file of the gate

The gate reads a TOML file. Its format and its defaults are in [The config file of the gate](../reference/gate-config.md). Set:

- `reststroke_url`: the address of the prefix of `reststroke.urls` ([Install in your project](../getting-started/install.md), step 3), for example `http://127.0.0.1:8000/reststroke/`.
- `reststroke_key_file`: the key file of step 1.
- `handle_secret_file`: the file that holds the handle secret, the secret that seals the handle of each waiting call, so that the gate keeps nothing for it. Make it where the gate runs, with no Django settings: `python -m reststroke.gate.new_handle_secret handle.secret`. The command writes 32 random bytes to the new file, readable only by its owner, prints nothing, and refuses a file that exists. The file holds `rsg1:` and 43 characters of base64url, so that a gate key copied in it makes the gate refuse to start. Keep it with the other key files, out of the settings of Django, and do not give it to reststroke: a broken-into reststroke that held it could make handles. A gate that has no `handle_secret_file`, or whose file is missing, empty, bad or whose last character sets the unused bits, does not start. All the instances of one gate share the secret; a new secret drops every handle that the old one sealed.
- one table `[servers.<name>]` for each tool server, with the `url` of its MCP endpoint (for example `http://127.0.0.1:9001/mcp`) and its `key_file`. The `url` is an absolute `http` or `https` URL with a host, else the gate stops at start with a message that names the server and the key. It holds no user and no password (`user:password@host`): the HTTP client would send them as `Authorization: Basic` in place of the tool key, so a tool server that checks its key would refuse each request, and the log would show the password. A `url` with either stops the gate at start, with a message that names the server and the key and never the value. Put no secret in a URL. The name of the server starts each tool name that the agent sees (`<server>_<tool>`), and MCP allows in a tool name only ASCII letters, digits, `_`, `-` and `.`, so the name has 1 to 126 characters of these kinds (the `_` and one character of the tool follow); another name stops the gate at start, with a message that names the server and the allowed characters. A full name over 128 characters can still reach the agent, because the gate learns the tool names only at the list. A key other than `url`, `key_file`, `mcp_revision` and `tool_time_limit` in the table stops the gate at start too, with a message that names the key and the server and never its value: a `time_limit` typed there would otherwise pass unseen, and it is the limit toward reststroke, not toward this server. Give the final address, with or without the last `/` as the server serves it: the gate follows no redirect, so that a call cannot go out twice, and its log names the address to use. The gate sends the tool key as `Authorization: Bearer <key>` in each request to that server. The server must refuse a request without it ({py:func}`reststroke.gate.server.tool_transport`). The table may also hold `mcp_revision`, `"2025-11-25"` or `"2026-07-28"`: the one MCP revision that the gate speaks to that server, for its list and for both paths of a call, whatever the revision of the agent. With no key it is 2025-11-25, also for a server that speaks both. Write `"2026-07-28"` for a server that speaks only that revision. The gate never changes the revision by itself, and it does not try the other one after an error: a server can describe the same tool differently in each revision, and the tool then goes to review, with no "accept" rule until a person reviews it ([A tool that changes](operator-tasks.md#a-tool-that-changes)), so you decide when. A value that is not one of the two revisions, or not a text, stops the gate at start with a message that names the server and the key. A server that agrees on a revision other than the named one, an older one such as 2025-06-18 included, is refused, as with the wrong revision below. A gate of 0.1.0a4 used a server that speaks only such an older revision; `mcp_revision` takes only the two values above, so the server must speak one of them. With the wrong revision the list of that server fails, its tools are missing and a call gives the agent `Unknown tool`; the log of the gate then has, for each failed list, one line that names the server, the revision in use and the value to try. Check the value, because a server that is down, that refuses the key, that speaks only an older revision or that redirects gives the same line. Next to it, FastMCP writes a line at WARNING with the error, which can hold the text of the tool server or the address of a redirect. The table may also hold `tool_time_limit`, the time in seconds (a finite number above 0) that each operation toward that server may take (the connect and then a list of its tools, also the one that the gate runs to find a called tool, or the connect and then the call; at the come back on a 2026-07-28 link, the connect, the list of all the pages of its tools, which the call needs for an argument that a tool marks with `x-mcp-header`, and the call); with none, nothing bounds the time of a call toward that server: the defaults of FastMCP stay (30 s to connect, 300 s to read), so that a long tool call is not cut, but the 300 s bound each wait for data, not the call. A tool server that sends an event at least once every 300 s keeps the call and its agent waiting with no end, and so does one that ends its stream after an event, because the MCP library opens the stream again each time. Set a `tool_time_limit` for a server that must not hold a call. At the end of the limit during a forward, the list before the call included, the agent gets `forward_failed`, the gate reports no outcome and does not send the call again, because the call may have run (at the end of the limit during that list, it has not run, and the gate does not send it either). During the list, the tool server stays closed. When the tool server does not answer the close of the session either, FastMCP waits up to 5 s more (`client_disconnect_timeout`). One call of an agent can make several of these operations (FastMCP lists the tools again before it answers `Unknown tool`, and the call follows a list), each with its own limit and its own close; at the end of the limit during a list, the agent gets the FastMCP error `Unknown tool`, or `no_answer` when FastMCP still finds the tool in its cache of 300 seconds. Do not take it for `time_limit`: `time_limit` is the limit toward reststroke. On a 2026-07-28 link, the gate copies the value of such a marked argument into its HTTP header, from the stored call, on both paths; a list that fails at the come back, before the call, gives `forward_failed` and no call. A log message of a tool server does not reach the agent, and the gate drops it. The library under the gate still writes two things in the log of the gate: at the level DEBUG (step 13), each message of a tool server and the arguments of the calls; at WARNING, a short extract of a log message that breaks the MCP format.

Keep the tool keys and the handle secret in the secret store of your host, in files that only the gate reads, and not in the settings of Django. Then a broken-into Django gives no key, no route to the tools and no way to make a handle.

Four more keys are optional: `time_limit` (the limit of each request of the gate to reststroke), `host`, `port` and `allowed_hosts`. Their defaults are in [The config file of the gate](../reference/gate-config.md#the-top-level). The table `[logging]` is optional too: it gives the gate the logging setup of the host (step 13).

The gate checks the Host header of each request, and answers HTTP 421 to a host that is not allowed, so that a web page in a browser cannot reach it by DNS rebinding. It always allows 127.0.0.1, `localhost`, `::1` and the local address of the connection. Set `allowed_hosts` when the gate listens on an address other than 127.0.0.1 or runs behind a proxy: list each host name that the agents or the proxy put in the Host header, without the port and, for an IPv6 address, without brackets (`fd00::1`), for example `allowed_hosts = ["gate"]` for agents that call `http://gate:8100/mcp`. An agent sends no Origin header; the gate answers HTTP 403 to a request whose Origin header is not allowed.

At start, the gate refuses a key file that is not valid UTF-8 or whose key holds a character outside visible ASCII (`!` to `~`), with an error that does not show the key. The same rule holds for the key file of each tool.

When the gate and the app are not on the same machine, use an `https://` address in `reststroke_url`: anyone who reads the key acts as the gate. The link to reststroke trusts the authorities of `SSL_CERT_FILE`, else those of `SSL_CERT_DIR`, else the system store of the machine, as the links of the gate to the tool servers do. `SSL_CERT_FILE` replaces the system store, it does not add to it: when reststroke uses a certificate of a private authority, the file holds that authority and, for a tool server that uses a public one, the public authorities too. A file or a folder that cannot be read refuses each call, with the error type in the log. The gate reads these variables at each call. The proxies of the environment (`HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY`) are not used on this link. Behind Apache mod_wsgi, set `WSGIPassAuthorization On`, else the key does not reach Django.

## 4. Start the gate

On the machine where the extra `gate` is installed:

```sh
python -m reststroke.gate gate.toml
```

The log shows `gate starting on http://127.0.0.1:8100/mcp in key mode`, with the host and the port of the config; with a `[sign_in]` table, the line ends with `in sign-in mode`. The agents connect to this address. A config that the gate cannot use stops it with `gate not started: <error>`.

At an upgrade, deploy reststroke before the gate. The gate runs an accepted call at the come back only when the later answer of reststroke gives the content of the call; with an older reststroke, the agent gets `pending` and the gate logs a WARNING line `code=bad_content` ([ADR-004, Consequences](../adr/004-gate-interface.md#consequences)).

### Agents on other machines

When the agents or the tool servers are on other machines:

- Put a reverse proxy in front of the gate for TLS; the gate serves plain HTTP. Set `proxy_buffering off` and a read timeout and a send timeout of at least 300 s, because MCP streams its answers and a tool call can last that long. The host name that the proxy forwards in the Host header (`proxy_set_header Host $host;` in nginx) must be in `allowed_hosts`, else the gate answers 421 to each request. The agents use an `https://` URL for the gate, because an agent sends its key, or the token of the user, as a bearer token.
- **Hybrid key exchange.** The protection of each link between machines is the one of the proxy or the VPN. Its public-key key exchange may fall to a future quantum computer or to new cryptanalysis, and traffic recorded today could then be read. Set the TLS proxy in front of the gate, in front of reststroke and in front of each tool server on another machine to offer the group `X25519MLKEM768`, a hybrid of X25519 and ML-KEM: a recorder reads nothing while X25519 or ML-KEM holds ([RFC 10024, section 3](https://www.rfc-editor.org/rfc/rfc10024.html#section-3)). If both fall, a recorder reads the traffic. OpenSSL 3.5 or later [offers it by default](https://github.com/openssl/openssl/blob/openssl-3.5/NEWS.md), nginx takes the default list of its OpenSSL ([`ssl_ecdh_curve auto`](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#ssl_ecdh_curve)), and Go 1.24 or later [offers it by default](https://go.dev/doc/go1.24#cryptotlspkgcryptotls). A client or a server without the group falls back to X25519 with no error, so only a check shows the group.
- **Check the group.** The gate is the TLS client of reststroke and of each tool server, so the Python that runs the gate must link OpenSSL 3.5 or later. On the machine of the gate, run this command with the Python of the gate; the version must be 3.5 or later ([`ssl.OPENSSL_VERSION`](https://docs.python.org/3.15/library/ssl.html#ssl.OPENSSL_VERSION)):

  ```sh
  python -c "import ssl; print(ssl.OPENSSL_VERSION)"
  ```

  To read the group that a proxy chooses, save this script as `tls_group.py` and run it with Python 3.15 or later, linked with OpenSSL 3.5 or later, because [`SSLSocket.group()`](https://docs.python.org/3.15/library/ssl.html#ssl.SSLSocket.group) needs 3.15. It opens a TLS connection and prints the OpenSSL version, the TLS version and the group:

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

  The third argument is a file of trusted certificates, for a proxy with a private certificate. The line must end with `TLSv1.3 X25519MLKEM768`; with `x25519`, one side lacks the group. Run it for the proxy of the gate, of reststroke and of each tool server.
- **The link to the model provider.** reststroke is not on it, and the provider runs the other side, so reststroke cannot protect it or check it. The host gives the agent program a TLS library that offers `X25519MLKEM768`, and checks the group that its provider chooses with the script above. The agent sends the tool arguments and results to its provider on this link.
- Use an `https://` URL for each tool server on another machine, because the gate sends each tool key as a bearer token.
- Run the gate with a restart policy. A restart keeps the handles (step 10), but the MCP sessions of the agents live in the memory of one process: several instances of a gate share one handle secret and need a routing that keeps each session on its instance, and a restart ends the sessions.
- In key mode, each HTTP request with an agent key costs one request to reststroke, and a tool call costs two. In sign-in mode (step 12) the gate checks no key at the header, so a tool call costs one. A proxy in front of the gate can limit the request rate.
- Put no secret in a URL (`reststroke_url`, the `url` of a tool server), because the HTTP client of the gate logs each request URL at INFO level, the level of the gate with no `[logging]` table (step 13).
- The gate keeps nothing for a waiting call, so the waiting calls do not grow its memory: reststroke stores each call, and the handle carries what the come back checks.

## 5. Add an agent

Each agent sends its own key in each call (and, in key mode, in each HTTP request), so that the gate and reststroke know which agent calls. In the admin, add the agent under "Agents". Write its purpose, a text that says what the agent is for: the person who decides a call reads it, so the form requires it. You may also choose a contact group, the team to ask about the agent; the contact gives no right. It has no key yet.

## 6. Make the key of the agent

Open the agent, click "Make a new key" ("Créer une nouvelle clé" in French), then confirm. The page shows the key once, because reststroke keeps only its hash: copy it to the config of the agent program.

In sign-in mode (step 12), the header holds the token of the user, not this key: the program sends the key only in the `_meta`, as below.

Otherwise the program sends the key in the header `Authorization: Bearer <key>` of each HTTP request to the gate, `tools/list` and the come back included. A request with no key, with a scheme other than `Bearer`, or with an unknown key is refused at the gate, and the gate asks the tool servers nothing. If reststroke does not answer, the request is refused too and the program can send it again later ([The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode)).

The program also sends the key in the `_meta` of each `tools/call`, under the key `io.github.tryph0n.reststroke/agent_key`, and the gate passes it to reststroke. The program sends the same key in the `_meta` of each `reststroke-answer` call, so that only the agent that sent a pending call can come back for it; another key gets `unknown_handle`. In key mode, with a valid key in the header, a call with no key in the `_meta` still gets `missing_field`, and a call with an unknown key in the `_meta` still gets `no_answer`; neither is stored.

A new key stops the old one at once. The calls of the agent that wait, or that a person accepted and that the gate did not forward yet, are refused for good, with the reason `agent_key_changed`: the agent program sends them again with the new key.

The key can also have an end date, set on the same page ("Key end date"). The day is a day of the time zone of the project and it is included: in key mode, the gate refuses each HTTP request of the agent on a later day with a 403 `agent_key_ended` and nothing is stored (one WARNING line). In both modes, the scheduled command `expire_calls` refuses each call of the agent that waits or that a person accepted, at its first run after midnight, with the stored reason `agent_key_ended`; the refusal is for good, also when you move the end date to a later day or clear it. In sign-in mode, a call that arrives on a later day is refused at entry with the same reason, and the forward refuses an open call that the command has not yet reached, also after a later acceptance. Nothing is saved when the day passes: the command and the forward check it. A new key keeps the end date. To end the use of an open call at once, disable the agent or make a new key.

## 7. Set the requesters of the agent

On the same page, set the requesters of the agent: the users and the groups for whom it may act. A call whose requester is not in the list (a user, or a member of a listed group) is refused with the reason `not_allowed`, and so is each call of an agent with an empty list.

A requester who leaves the list loses the calls of that agent that wait or that a person accepted and that the gate did not forward yet: they are refused for good, with the reason `not_allowed` (`requester_left_list` if the list names the requester again). The page of the agent checks the list once, after its last field, so a save that moves a requester from the person entry to a group that holds them, or from one listed group to another, keeps the calls. Outside such a save, a removal refuses at once. So:

- If your page of the users changes the groups of a person, make it inherit `reststroke.admin.OneListChangeAdmin`. It checks the lists once (above), and it gives the person who saved the page to the {py:class}`reststroke.models.GroupMembershipEntry` records of the persons added to or removed from a group, and to the {py:class}`reststroke.models.PersonStatusEntry` records of the superuser and active flags; a page that does not inherit it writes these records with no person, and so does a change in code.
- Code that moves a requester runs its writes in `with reststroke.agent_lists.one_change():`.

A person with the change permission on agents sees every user name and group name on this page, because the person picks the list among them.

## 8. Disable an agent

To stop an agent, clear "Active" ("Actif" in French) on its page. In key mode, its HTTP requests then get the refusal `agent_disabled` at the gate ([The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode)), and no call is stored. In sign-in mode the gate does not check the key at the header, so the request passes. Each call of a requester in the list of the agent is refused at the arrival with the reason `agent_disabled` and is stored as a refusal; a requester outside the list gets `not_allowed` and is stored as a refusal, and a name with no account also gets `not_allowed` at the gate but nothing is stored, because reststroke answers the error `unknown_requester` ([Errors](../reference/gate-interface.md#errors)). Update the gate with reststroke: a gate of an earlier version does not read the new statuses of the errors, and gives the agent `no_answer` for an unknown name ([Errors](../reference/gate-interface.md#errors)). In key mode, a call whose request passed the check before the disable is also refused with the reason `agent_disabled`. In both modes, so are the calls of the agent that wait or that a person accepted and that the gate did not forward yet. They stay refused if you enable the agent again, so the agent program sends a new call.

A person who decides the calls of an agent can stop it too, from the page of one of its calls in the inbox, if you give them the permission "Can stop an agent from the inbox" (`reststroke.stop_agent`, on the model "agent"). Give it to a group in the admin, as for the other rights; it is apart from the permission to change an agent, which also makes keys and sets the requesters, and it counts for each agent whose call the person may decide. The page of the call then shows "Stop the agent" while the agent is active, and asks to confirm: all the open calls of the agent are refused for good, also the calls that the person cannot see. The inbox has no restart: an administrator enables the agent again here, as above.

Code that disables agents calls `save()` on each agent, not `QuerySet.update()`. The admin and the stop from the inbox record each stop and each restart in an {py:class}`reststroke.models.AgentStateEntry`, with the agent and the person who acted; code that saves the agent writes no record.

## 9. Set up the agent program

The program of the agent speaks MCP to the gate, at the address that the gate logs at start (step 4).

- **The header.** In key mode, the program sends `Authorization: Bearer <agent key>` on each HTTP request (step 6). With FastMCP, `StreamableHttpTransport(url, auth="<agent key>")` does it. In sign-in mode it sends the token of the user instead (step 12).
- **MCP revisions.** The gate accepts the revisions in {py:data}`reststroke.gate.revisions.ACCEPTED_REVISIONS`. A request whose `MCP-Protocol-Version` header names another revision is refused. An `initialize` that offers another revision gets {py:data}`reststroke.gate.revisions.SESSION_REVISION` instead.
- **Tool names.** The agent sees each tool as `<server>_<tool>`, where `<server>` is the name of the table `[servers.<name>]` of step 3.
- **The `_meta` of each `tools/call`.** Each field is a key of the `_meta`, under the prefix `io.github.tryph0n.reststroke/`.
  - Required: `agent_key`, `requester` (the user name of a user of the host, see [what reststroke needs from the user model](../getting-started/install.md#what-reststroke-needs-from-the-user-model)), `session_reference` and `origin_reference`. A call with no value for one of them is refused with `missing_field` and is not stored. In sign-in mode `requester` is not required, and the gate ignores it: the requester is the value of the claim `requester_claim` of the token.
  - Optional: `requester_message`, `justification` and `evidence`.

  [The arrival](../reference/gate-interface.md#the-arrival) gives the rule of each field. The names are listed in {py:data}`reststroke.gate.server.REQUIRED_FIELDS` and {py:data}`reststroke.gate.server.OPTIONAL_FIELDS`. Step 6 gives `agent_key`, and its use at the come back.

The program sends, as `requester_message`, the message of the requester that started the run, and never text that the model wrote. The decision view shows this text with the label "Message of the requester, sent by the agent" and the tag "Not verified", and reststroke cannot check who wrote it. Text that the model writes goes in `justification` or `evidence`.

## 10. Read what the agent gets back

The answer of a call depends on the decision:

- `yes`: the agent gets the result of the tool.
- `no`: the agent gets a tool execution error with the reason. The codes that the agent gets are in [The codes that the agent gets](../reference/gate-interface.md#the-codes-that-the-agent-gets).
- `pending`: a person must decide. The agent gets a tool execution error with the handle, the deadline and the text `next` ([What the agent gets](../reference/gate-interface.md#what-the-agent-gets)). The agent then comes back with the tool `reststroke-answer`, which takes one argument, `handle`, and the same agent key in the `_meta` (step 6).

The rules of a handle are in [The handle of the gate](../adr/004-gate-interface.md#the-handle-of-the-gate):

- It lives until the deadline. After the deadline, the come back gets `call_expired`. A call that a person accepted before the deadline is then not forwarded and keeps the status "accepted" ([Scheduled command](../explanation/security-model.md#scheduled-command)).
- It belongs to the agent that sent the call: a come back with another agent key gets `unknown_handle`. In sign-in mode it also belongs to the user of the call: a come back with the key of the call and the token of another user (another `iss` and `sub`) gets `unknown_handle`. Neither changes anything. A refreshed token of the same user gets the call.
- It sends the call once: after the gate forwarded the call, a come back gets `no` with an empty reason. This does not say that the call ran: the forward may have failed or been cancelled before the call reached its tool, so do not send the call again before a person has checked whether it ran. After a refusal, a come back gets `no` with the reason.
- A restart of the gate keeps it, when the gate reads the same handle secret. The MCP session ends with the restart: after a request that failed during a restart, the agent program opens a new connection and comes back with the same handle. A new handle secret makes it unknown (`unknown_handle`), and the agent program sends the call again.
- `call_changed` means that the server, the tool, the arguments or the requester of the call changed after the arrival, a rename of the requester included: the call does not run. The reasons and the limits are in [ADR-004, Reasons](../adr/004-gate-interface.md#reasons).

## 11. What each tool server gets

The gate sends a tool server the call, the requester that reststroke recorded, in the `_meta` key `io.github.tryph0n.reststroke/requester`, and the stable identifier of the call, in the `_meta` key `io.github.tryph0n.reststroke/stable_id`. It sends no `_meta` value of the agent; the link sets its own keys, such as its `progressToken` and, on a 2026-07-28 link, `io.modelcontextprotocol/protocolVersion`, `clientInfo`, `clientCapabilities` (empty) and `logLevel` (`debug`), all under that prefix. Only the gate can set these keys, so a tool server trusts them as it trusts its tool key. See [The forward](../adr/004-gate-interface.md#the-forward). What a read tool returns is the subject of another page of this guide. The gate checks that the requester of the forward is the one that it checked: another one gives the agent `call_changed` and the tool gets nothing.

## 12. Connect an authorization server

Skip this step to keep the agent key mode. In sign-in mode, the end user signs in at an authorization server, the agent program sends the token of the user in the header `Authorization: Bearer <token>` of each HTTP request, and the gate takes the requester from the token. The mode covers the whole gate: with it on, the header holds the token, not the agent key. The decisions and their reasons are in [ADR-007](../adr/007-gate-sign-in.md); what the mode proves, and what it does not, is in the [Security model](../explanation/security-model.md). The gate refuses an `http` URL in `issuer`, `jwks_url` or `resource_url` at start, because MCP requires HTTPS for the authorization server and whoever changes the answer of `jwks_url` on the link can sign a token that the gate accepts; for a setup on one machine, set `allow_plain_http = true` in `[sign_in]` (see below). The setup for production (the authorization server, the proxy, the trust of a private authority, the end of an access) is in [Set up the sign-in mode for production](sign-in-production.md).

Add the table `[sign_in]` to the config file of step 3. Each key is required, except `scopes`; a missing key or a bad value stops the gate at start. A name that the gate does not know also stops it, in the file and inside `[sign_in]`: a misspelt `[signin]` gives `gate not started: config: unknown table or key 'signin'`, not a silent start in key mode. The start line says `in key mode` or `in sign-in mode`. The rule of each key is in [The config file of the gate](../reference/gate-config.md#the-sign-in-mode).

```toml
[sign_in]
issuer = "https://idp.example/realms/a"
jwks_url = "https://idp.example/realms/a/protocol/openid-connect/certs"
audience = "https://gate.example/mcp"
resource_url = "https://gate.example/mcp"
requester_claim = "preferred_username"
client_ids = ["agent-program"]
scopes = ["openid"]
```

- `issuer`, `jwks_url`: the issuer (`iss`) and the URL of the signing keys of the authorization server.
- `audience`: the value that the authorization server puts in `aud` for this gate.
- `resource_url`: the address of the gate as the agent programs use it. It must end with `/mcp`.
- `requester_claim`: the claim that holds the user name of the requester in reststroke.
- `client_ids`: the client IDs of the agent programs that may send tokens.
- `scopes`: the scopes that the gate publishes as `scopes_supported`, `["openid"]` by default. Set another list when your authorization server does not use `openid`. The list is never empty.
- `allow_plain_http`: a TOML boolean, `false` when missing; any other value stops the gate at start. With `false`, an `http` URL in `issuer`, `jwks_url` or `resource_url` stops the gate at start with `gate not started: config: [sign_in]: ...`; the line names the key and `allow_plain_http`, never the URL. Set `true` only for a setup on one machine, with no other machine on the link: each `http` URL then writes one WARNING `plain_http` at start, so that the setup stays visible in the logs.

Ask the team of the authorization server for:

- its issuer, and the URL of its signing keys that the gate can reach;
- a scope, or a mapper, that gives a token with the gate URL in `aud`, the value of `audience`;
- one client for each agent program, so that `client_ids` lists only those clients;
- a user name claim that the user cannot change, because reststroke finds the requester by this name;
- the right to offline tokens for the users: a stock MCP client (FastMCP 4.2.6 with MCP SDK 2.3.0) also asks for the scope `offline_access` when the authorization server lists it, and a server such as Keycloak then refuses the token step for a user that has no right to offline tokens.

The agent program sends the token in the header of each HTTP request, and its agent key in the `_meta` of each call and of each come back (step 6). The gate refuses a request with no valid token with HTTP 401 and a pointer to its protected resource metadata, which a client reads to find the authorization server. A person is a requester only when the list of the agent names them (step 7), and when they have an account in reststroke.

## 13. Send the logs to a tool of the host

reststroke ships no log handler, collector or exporter: the host chooses its tool (a file that a shipper reads, syslog, a collector that runs beside reststroke) and sends the lines of both processes to it. The two processes take their setup from two places.

**The app.** The `LOGGING` setting of the Django project gives the level, the format and the handlers of the loggers of reststroke, which [Public API](../reference/public-api.md#logger-names) lists.

**The gate.** The gate never reads `LOGGING`. Add a table `[logging]` to its config file (step 3). It is a dictionary of [`logging.config.dictConfig`](https://docs.python.org/3/library/logging.config.html#dictionary-schema-details), the same form as `LOGGING`, written in TOML:

```toml
[logging]
version = 1

[logging.formatters.plain]
format = "%(asctime)s %(name)s %(levelname)s %(message)s"

[logging.handlers.file]
class = "logging.FileHandler"
filename = "/var/log/reststroke/gate.log"
formatter = "plain"

[logging.root]
handlers = ["file"]
level = "INFO"
```

- With no `[logging]` table, the gate logs at the level INFO to standard error, as before.
- To filter or alert on the kind of event, add `%(reststroke_event)s` to the format and `defaults = { reststroke_event = "-" }` to the formatter (lines of uvicorn and FastMCP carry no code); the codes are in [Public API](../reference/public-api.md#log-record-fields).
- The setup replaces that start setup, so a line is not written twice. It holds for all the loggers of the process: those of the gate (`reststroke.gate.*`), and those of FastMCP (`fastmcp`) and uvicorn (`uvicorn`, `uvicorn.access`), the libraries that run the gate. A setup that gives handlers to the root logger only is enough: the lines of the gate and of both libraries reach them. A setup may also name `fastmcp` or one of the `uvicorn` loggers to route it apart.
- The gate sets `disable_existing_loggers` to false unless the setup sets it, because the default of `dictConfig` (true) turns off the loggers of the gate, which exist before the setup is applied.
- A setup that the gate cannot apply (a class that does not exist, a table that is not a `dictConfig` dictionary, a file that cannot be opened) stops the gate at start with `gate not started: logging: <error>`, so that a gate does not run with its lines going elsewhere. The message holds no key of the gate. The setup may name any Python class, as `LOGGING` may: whoever writes the config file already controls the gate.

A handler that sends over the network blocks the process while the network is slow, and the gate answers requests in the same process. Put a queue in front of it: a `logging.handlers.QueueHandler` takes the line at once, and a listener that sends it from another thread (the gate starts the listener of each queue handler that has a `handlers` list; a `LOGGING` setting needs `logging.getHandlerByName("queue").listener.start()` and `atexit.register(logging.getHandlerByName("queue").listener.stop)` in code, so that the last lines are sent) ([Python, `QueueHandler`](https://docs.python.org/3/library/logging.handlers.html#queuehandler); the `handlers` key of a `QueueHandler` in `dictConfig` needs Python 3.12). The root logger then has the queue handler, and the handler that sends is only in the `handlers` list of the queue handler:

```toml
[logging.handlers.out]
class = "logging.handlers.SocketHandler"
host = "127.0.0.1"
port = 9020

[logging.handlers.queue]
class = "logging.handlers.QueueHandler"
handlers = ["out"]
respect_handler_level = true

[logging.root]
handlers = ["queue"]
level = "INFO"
```

Do the same in the `LOGGING` setting of the app. At a stop by SIGTERM or Ctrl+C, the gate sends the lines still in the queue before it ends; a SIGKILL loses them. The `atexit` stop of the app sends them only when its process ends through Python: an app server that ends it by the default action of a signal, as uvicorn does at SIGTERM, loses them.

Each line of reststroke and of the gate also gives the code of its kind of event and each value of its text as attributes of its log record, with the prefix `reststroke_` (for example `reststroke_event` and `reststroke_call_id`), so a log tool can filter and alert on them: a line about a call names it with the identifier of its audit entries and, where the process has it, the stable identifier that the tool gets. [Public API](../reference/public-api.md#log-record-fields) lists the codes and the names. The text of a line can change in any release, except the form of the line of each transition; the attributes stay the same.
