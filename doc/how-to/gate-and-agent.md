# Run the gate and add an agent

The {term}`gate` is the process that holds the {term}`tool keys <tool key>`: it asks reststroke about each call before it forwards the call to a {term}`tool server`. This page connects a gate to reststroke on one machine, then adds an {term}`agent` whose calls pass through it.

The page makes four keys. Each one lives in one place:

| Key | How you make it | Where it lives |
| --- | --- | --- |
| {term}`gate key` | `python manage.py new_gate_key` (step 1) | A file that only the gate reads; reststroke keeps its hash |
| {term}`handle secret` | `python -m reststroke.gate.new_handle_secret` (step 3) | A file that only the gate reads; reststroke never gets it |
| tool key | The tool server checks it; its host sets it | A file that the `key_file` of `[servers.<name>]` names (step 3) |
| {term}`agent key` | "Make a new key" on the page of the agent in the admin (step 6) | The config of the {term}`agent program`; reststroke keeps its hash |

:::{note}
Steps 1 to 11 set the {term}`key mode`: the agent program proves itself with its agent key and names the {term}`requester`. Step 12 is optional and turns on the {term}`sign-in mode`: the end user signs in, and the gate takes the requester from the {term}`token`. Steps 4, 6, 8, 9 and 10 say what changes in that mode.
:::

## Before you start

- The quick start of [Install in your project](../getting-started/install.md#quick-start), done: a Django project with reststroke, served at `http://127.0.0.1:8000/`.
- On the machine of the gate, Python 3.12 or later with the extra `gate`: `pip install "django-reststroke[gate]"`.
- A tool server whose MCP endpoint refuses each request without its tool key, and that key in a file, here `docs.key`.

## 1. Make the key of the gate

In the folder of the Django project, write a new gate key to a file:

```sh
python manage.py new_gate_key gate.key
```

The command prints the hash of the key, 64 hexadecimal digits, and does not show the key. The new file `gate.key` is readable only by its owner; the command refuses a file that exists.

The gate sends this key to reststroke in each request. reststroke answers only a gate whose key it knows: any other client gets `unknown_gate` on each route ([Errors](../reference/gate-interface.md#errors)).

## 2. Add the hash to the settings

Add the hash to [`RESTSTROKE_GATE_KEY_HASHES`](../reference/settings.md#reststroke_gate_key_hashes) in the settings of the project:

```python
RESTSTROKE_GATE_KEY_HASHES = [
    "<the hash that new_gate_key printed>",
]
```

reststroke now answers the gate that holds `gate.key`, and keeps only the hash. Behind Apache mod_wsgi, also set `WSGIPassAuthorization On`: else the key does not reach Django, and each request of the gate gets `unknown_gate`.

To replace a key without a stop, follow [A leaked gate key](operator-tasks.md#a-leaked-gate-key).

## 3. Write the config file of the gate

On the machine of the gate, in the folder that holds `gate.key` and `docs.key`:

1. Make the handle secret, which seals the {term}`handle` of each waiting call:

   ```sh
   python -m reststroke.gate.new_handle_secret handle.secret
   ```

   The command needs no Django settings and prints nothing. It writes the new file `handle.secret`, readable only by its owner, and refuses a file that exists.

2. Write the file `gate.toml`, with one table `[servers.<name>]` for each tool server:

   ```toml
   reststroke_url = "http://127.0.0.1:8000/reststroke/"
   reststroke_key_file = "gate.key"
   handle_secret_file = "handle.secret"

   [servers.docs]
   url = "http://127.0.0.1:9001/mcp"
   key_file = "docs.key"
   ```

   The gate reads the file at start (step 4). `reststroke_url` is the address of the prefix of `reststroke.urls` ([Include the URLs](../getting-started/install.md#include-the-urls)). A relative path is relative to the folder of the file.

   The gate sends the tool key as `Authorization: Bearer <key>` in each request to that server ({py:func}`~reststroke.gate.server.tool_transport`). The server must refuse a request without it.

:::{warning}
Keep the key files and the handle secret out of the settings of Django. Put them in files that only the gate reads, such as the secret store of the host. A broken-into Django then gives no tool key, no route to the tools and no way to make a handle.

Do not give the handle secret to reststroke either: a broken-into reststroke that held it could make handles.
:::

[The config file of the gate](../reference/gate-config.md) gives each other key and its default, such as the time limits and the logs. Set [`allowed_hosts`](../reference/gate-config.md#allowed_hosts) when the gate listens on an address other than 127.0.0.1, or runs behind a proxy. When the gate and the app are on two machines, use `https://` in `reststroke_url` ([Run the gate across machines](gate-on-other-machines.md#4-use-https-toward-reststroke-and-the-tool-servers)).

## 4. Start the gate

On the machine of the gate:

```sh
python -m reststroke.gate gate.toml
```

The log shows `gate starting on http://127.0.0.1:8100/mcp in key mode`, with the host and the port of the config. The agents connect to this address. With a table `[sign_in]` (step 12), the line ends with `in sign-in mode`.

A config that the gate cannot use stops it with `gate not started: <error>`. `gate not started: the installed OpenSSL has no AES-GCM-SIV` means that `cryptography` uses an OpenSSL without the cipher of the handles. Install the wheel of `cryptography` from PyPI, which brings its own OpenSSL ([cryptography, Installation](https://cryptography.io/en/latest/installation/)).

:::{warning}
At an upgrade, deploy reststroke before the gate. The gate runs an accepted call at the {term}`come back` only when the later answer of reststroke gives the content of the call. With an older reststroke, the agent gets `pending` and the gate logs a WARNING line `code=bad_content` ([ADR-004, Consequences](../adr/004-gate-interface.md#consequences)).

Then update the gate too: an older gate reads the errors of reststroke in the old way ([Errors](../reference/gate-interface.md#errors)).
:::

## 5. Add an agent

In the admin, under "Agents", add the agent with its name and its purpose, then click "Save and continue editing". The page of the agent then shows "No key yet." and the link "Make a new key": the agent cannot call before step 6.

The purpose says what the agent is for. The {term}`person who decides` a call reads it, so the form of a new agent requires it. The optional contact group is the team to ask about the agent; it gives no right.

The page of an agent refuses a save when it is out of date: when another person stopped the agent, changed its lists or its end date after you opened the page, nothing is stored, and the page asks you to open it again. A save never undoes a new key.

## 6. Make the key of the agent

On the page of the agent, click "Make a new key", then confirm with the button "Make a new key". The page shows the agent key once, because reststroke keeps only its hash: copy it to the config of the agent program.

The program sends the key in the `_meta` of each `tools/call` and of each `reststroke-answer` call (step 9). In key mode, it also sends the key in the header `Authorization: Bearer <key>` of each HTTP request, `tools/list` included. In sign-in mode, this header holds the token of the user instead (step 12).

In key mode, the gate refuses a request whose header holds no key of an active agent, before it reads the request. [The refusals of the gate in key mode](../reference/gate-interface.md#the-refusals-of-the-gate-in-key-mode) gives each case.

With a valid key in the header, a call with no key in the `_meta` gets `missing_field`. A call with an unknown key there gets `no_answer`. Neither call is stored.

A new key stops the old one at once. Each {term}`open call` of the agent is refused for good with `agent_key_changed`. The agent program can send them again with the new key, as new calls.

Optional: set the "Key end date" on the same page, the last day on which the key works, in the time zone of the project. A new key keeps it. After that day:

- In key mode, the gate refuses each HTTP request of the agent with a 403 `agent_key_ended`, and stores nothing.
- In sign-in mode, a new call is refused at entry with `agent_key_ended`, and the forward refuses an open call, also after a later acceptance.
- In both modes, the scheduled command `expire_calls` refuses each open call of the agent at its first run after the day, with `agent_key_ended`. The refusal is for good, also when you move the date later or clear it.

Nothing is saved when the day passes: the command and the forward check it. To end the open calls at once, disable the agent (step 8) or make a new key.

## 7. Set the requesters of the agent

On the same page, choose the users under "Requesters" and the groups under "Requester groups", then save. The agent may now act for each listed user and each member of a listed group. A call for another requester is refused with `not_allowed`, and so is each call of an agent with empty lists.

A requester who leaves the list loses the open calls of that agent. They are refused for good with `not_allowed`, or `requester_left_list` if the list names the requester again.

The page of the agent checks the list once, after its last field. So a save that moves a requester from the user entry to a group that holds them keeps the calls. So does a move from one listed group to another.

:::{warning}
Outside such a save, each removal refuses at once, so a move in two writes refuses the open calls of the requester:

- If your page of the users changes the groups of a person, make it inherit {py:class}`~reststroke.admin.OneListChangeAdmin`. It checks the lists once for each save, and gives the person who saved the page to the {py:class}`~reststroke.models.GroupMembershipEntry` and {py:class}`~reststroke.models.PersonStatusEntry` records. Without it, these records have no person, and so do the records of a change in code.
- Code that moves a requester runs its writes in `with reststroke.agent_lists.one_change():`.
:::

A person with the change permission on agents sees each user name and group name on this page, because they choose the list among them.

## 8. Disable an agent

On the page of the agent, clear "Active", then save. Each new call of the agent is then refused, and each of its open calls is refused for good:

| Place | Key mode | Sign-in mode |
| --- | --- | --- |
| An HTTP request of the agent | Refused at the gate with a 403 `agent_disabled`; nothing is stored | Passes: the gate checks the token, not the agent key |
| A new call for a requester in the list | Refused with `agent_disabled` and stored, for a request that passed the key check before the disable | Refused with `agent_disabled`, and stored as a refusal |
| A new call for a requester outside the list | Refused with `not_allowed` and stored, for a request that passed before the disable | Refused with `not_allowed`, and stored as a refusal |
| A new call for a name with no account | `not_allowed`, and nothing is stored, for a request that passed before the disable | `not_allowed`, and nothing is stored: reststroke answers the error `unknown_requester` |
| An open call | Refused for good with `agent_disabled` | The same |

These calls stay refused if you enable the agent again, so the agent program sends a new call.

Optional: let the persons who decide the calls of an agent {term}`stop it <stop an agent>` from the inbox. Give their group the permission "Can stop an agent from the inbox" (`reststroke.stop_agent`, on the model "agent").

The page of a call they may decide then shows "Stop the agent" while the agent is active, and asks to confirm. A stop refuses each open call of the agent, also the calls that the person cannot see and the accepted calls that did not leave. The page gives no number of calls. The inbox has no restart: an administrator enables the agent again on this page.

This permission is apart from the change permission on agents, which also makes keys and sets the requesters. The admin and the inbox record each stop and restart in an {py:class}`~reststroke.models.AgentStateEntry`, with the person who acted. Code that disables agents calls `save()` on each agent, not `QuerySet.update()`, and writes no record.

## 9. Set up the agent program

In the agent program, connect to the address of step 4, and send these keys in the `_meta` of each `tools/call`:

```json
{
  "io.github.tryph0n.reststroke/agent_key": "<agent key>",
  "io.github.tryph0n.reststroke/requester": "alice",
  "io.github.tryph0n.reststroke/session_reference": "run-42",
  "io.github.tryph0n.reststroke/origin_reference": "chat-7/message-3"
}
```

The gate passes them to reststroke. Each key is a field under the prefix `io.github.tryph0n.reststroke/`:

| Field | Required | Value |
| --- | --- | --- |
| `agent_key` | Yes | The agent key of step 6 |
| `requester` | In key mode; the gate ignores it in sign-in mode | The user name of the requester ([What reststroke needs from the user model](../getting-started/install.md#what-reststroke-needs-from-the-user-model)) |
| `session_reference` | Yes | The reference of the {term}`session`, one run of the work of the agent |
| `origin_reference` | Yes | The {term}`origin reference`, which finds the request again in the AI tool |
| `requester_message` | No | The message of the requester that started the run |
| `justification` | No | A text of the model: why it makes the call ({term}`justification`) |
| `evidence` | No | A text of the model that supports the call ({term}`quoted text`) |

A required field that is missing, empty or not a text gives `no` with `missing_field` and the field, and nothing is stored. In sign-in mode, the requester is the value of the claim `requester_claim` of the token. [The arrival](../reference/gate-interface.md#the-arrival) gives the rule of each field; {py:data}`~reststroke.gate.server.REQUIRED_FIELDS` and {py:data}`~reststroke.gate.server.OPTIONAL_FIELDS` list them.

The program sends, as `requester_message`, the message of the requester that started the run, and never text that the model wrote. The {term}`decision view` shows it under "The agent says", marked "not verified". reststroke cannot check who wrote it. Text that the model writes goes in `justification` or `evidence`.

The connection:

- **The header.** In key mode, `Authorization: Bearer <agent key>` on each HTTP request; with FastMCP, `StreamableHttpTransport(url, auth="<agent key>")` sets it. In sign-in mode, the token of the user (step 12).
- **MCP revisions.** The gate accepts the revisions of {py:data}`~reststroke.gate.revisions.ACCEPTED_REVISIONS`, and refuses a request whose `MCP-Protocol-Version` header names another one. An `initialize` that offers another revision gets {py:data}`~reststroke.gate.revisions.SESSION_REVISION`.
- **Tool names.** The agent sees each tool as `<server>_<tool>`, where `<server>` is the name of its table `[servers.<name>]`, here `docs`.

## 10. Read what the agent gets back

The gate answers each call in one of three forms ([What the agent gets](../reference/gate-interface.md#what-the-agent-gets)):

| Answer | What the agent gets | What it does next |
| --- | --- | --- |
| `yes` | The result of the tool | Nothing more |
| `no` | A tool execution error with a `reason`, or with an `error` code of the gate | Reads the code ([The codes that the agent gets](../reference/gate-interface.md#the-codes-that-the-agent-gets)) |
| `pending` | A tool execution error with the `handle`, the `deadline` and the text `next` | Calls the tool `reststroke-answer` with the argument `handle`, and the same agent key in the `_meta` |

The stored codes and their labels are in [Reason codes](../reference/reason-codes.md). A handle lives until the {term}`deadline` ([The handle of the gate](../adr/004-gate-interface.md#the-handle-of-the-gate)). The come back with it gets:

| Case | The agent gets |
| --- | --- |
| No person has decided yet | `pending`, with the same handle |
| The deadline has passed | `call_expired`. A call that a person accepted before it is not forwarded, and keeps the status "accepted" ([Scheduled command](../explanation/security-model.md#scheduled-command)) |
| Another agent key, or in sign-in mode the token of another user (another `iss` and `sub`) | `unknown_handle`, and nothing changes. A refreshed token of the same user gets the call |
| The call was refused | `no` with the reason |
| The gate already forwarded the call | `no` with an empty reason (the helper `reststroke.gate.agent_side` gives `may_have_run` instead) |
| The server, the tool, the arguments or the requester changed after the {term}`arrival`, a rename of the requester included | `call_changed`, and the call does not run ([The check of the content](../reference/gate-behaviour.md#the-check-of-the-content)) |
| The gate has a new handle secret | `unknown_handle`: the agent program sends the call again |

:::{warning}
A `no` with an empty reason (the helper `reststroke.gate.agent_side` gives `may_have_run` instead) does not say that the call ran. The forward may have failed, or been cancelled before the call reached its tool. Do not send the call again before a person has checked whether it ran.
:::

A restart of the gate keeps the handles, when the gate reads the same handle secret. The MCP session ends with the restart. After a request that failed then, the agent program opens a new connection and comes back with the same handle ([A restart of the gate](operator-tasks.md#a-restart-of-the-gate)).

## 11. What each tool server gets

The gate sends a tool server the call with two keys in its `_meta`:

- `io.github.tryph0n.reststroke/requester`: the requester that reststroke recorded.
- `io.github.tryph0n.reststroke/stable_id`: the {term}`stable identifier` of the call.

It sends no `_meta` value of the agent, so a tool server trusts these keys as it trusts its tool key. The link of the gate adds its own MCP keys, such as its `progressToken` ([What a tool server gets](../reference/gate-behaviour.md#what-a-tool-server-gets)).

Before the call, the gate checks that the requester of the forward is the one that it checked. Another one gives the agent `call_changed`, and the tool gets nothing.

Make each read tool return only what the requester can see: see [The reads stay within the rights of the requester](host-advice.md#the-reads-stay-within-the-rights-of-the-requester).

## 12. Connect an authorization server

Optional: turn on the sign-in mode. The end user signs in at an {term}`authorization server`, and the gate takes the requester from the token. The mode covers the whole gate: the header of each request holds the token, not the agent key.

Add the table `[sign_in]` to `gate.toml`, then start the gate again:

```toml
[sign_in]
issuer = "https://idp.example/realms/a"
jwks_url = "https://idp.example/realms/a/protocol/openid-connect/certs"
audience = "https://gate.example/mcp"
resource_url = "https://gate.example/mcp"
requester_claim = "email"
client_ids = ["agent-program"]
scopes = ["openid"]
```

The start line ends with `in sign-in mode`. Each key is required except `scopes` and `allow_plain_http`, and [The sign-in mode](../reference/gate-config.md#the-sign-in-mode) gives the rule of each one. A misspelt `[signin]` gives `gate not started: config: unknown table or key 'signin'`, not a start in key mode.

- `requester_claim` names a claim that the user cannot change, because reststroke finds the requester by its value: see [One person for each value of `requester_claim`](sign-in-production.md#one-person-for-each-value-of-requester_claim).
- An `http` URL in `issuer`, `jwks_url` or `resource_url` stops the gate at start; the message names the key, not the URL. For a setup on one machine only, set `allow_plain_http = true` ([The sign-in URLs](../reference/gate-config.md#the-sign-in-urls)).

Ask the team of the authorization server for:

- its issuer, and the URL of its signing keys that the gate can reach;
- a scope, or a mapper, that gives a token with the gate URL in `aud`, the value of `audience`;
- one client for each agent program, so that `client_ids` lists only those clients;
- a user name claim that the user cannot change;
- the right to offline tokens for the users, because a stock MCP client also asks for the scope `offline_access` ([The right to offline tokens](sign-in-production.md#the-right-to-offline-tokens)).

The agent program sends the token in the header of each HTTP request. It sends its agent key in the `_meta` of each call and of each come back (step 6). [The two proofs of a call](sign-in-production.md#the-two-proofs-of-a-call) shows who checks each one.

A request with no valid token gets HTTP 401, with a pointer to the protected resource metadata of the gate. A client finds the authorization server there.

A person is a requester only when the list of the agent names them (step 7), and when they have an account in reststroke.

The decisions behind the mode are in [ADR-007](../adr/007-gate-sign-in.md); what it proves, and what it does not, is in [The requester](../explanation/security-model.md#the-requester). For production, follow [Set up the sign-in mode for production](sign-in-production.md).

## Check that it works

In key mode, send the gate a request with a key that no agent has:

```sh
curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer no-such-key" http://127.0.0.1:8100/mcp
```

It prints `401`: the gate reached reststroke with its key, and reststroke knows no agent with this key. `503` means that the gate got no usable answer, for example because reststroke is down or the hash of `gate.key` is not in `RESTSTROKE_GATE_KEY_HASHES`. The agent program can send the request again later.

When the tool list of a server fails, its tools are missing. A call to one of them then gives the agent one of these answers:

- `Unknown tool`, when the gate does not have the tool in its cache of 300 seconds; no call is stored.
- `no_answer`, when the last list failed and the gate still has the tool in that cache; no call is stored.
- `forward_failed`, when the last list passed, the server failed after it and the gate still has the tool in that cache, or when the agent comes back for an accepted call: the call is stored, and fails once the gate forwards it.

The gate logs one line for each failed list, which names the server, its revision and the value of [`mcp_revision`](../reference/gate-config.md#mcp_revision) to try.

A server that is down, that refuses the tool key or that redirects gives the same line. Next to it, FastMCP logs its error at WARNING, which can hold the text of the tool server or the address of a redirect.

## Limits

- In key mode, no token proves that the requester asked: whoever holds an agent key can call for each requester of its list ([The requester](../explanation/security-model.md#the-requester)).
- reststroke cannot check who wrote `requester_message`, `justification` or `evidence`: they are what the agent program sends.
- A log message of a tool server does not reach the agent. At the level DEBUG, the library under the gate logs each message of a tool server and the arguments of the calls ([Send the logs](send-the-logs.md)). At WARNING, it logs a short extract of a log message of the tool server that breaks the MCP format.

## Next steps

- [Add a tool](add-a-tool.md): reststroke refuses a call to a tool that it does not know. Until the host adds the tool, a call for a requester of the agent gets `no_answer` and is not stored.
- [Run the gate across machines](gate-on-other-machines.md): the proxy with TLS, the hybrid key exchange, and HTTPS toward reststroke and the tool servers.
- [Send the logs](send-the-logs.md): the logs of the app and of the gate, sent to a tool of the host.
- [Connect a LangGraph agent](langgraph-agent.md): an agent program that calls a tool through the gate and waits for a person.
- [Connect an agent framework](agent-frameworks.md): the FastMCP client, the OpenAI Agents SDK and Pydantic AI.

## See also

- ADR-004, ["The identity of the gate"](../adr/004-gate-interface.md#the-identity-of-the-gate) and ["The identity of the agent"](../adr/004-gate-interface.md#the-identity-of-the-agent): the rules behind each step.
- [Gate interface](../reference/gate-interface.md): the routes between the gate and reststroke, and what the agent gets.
- [The config file of the gate](../reference/gate-config.md): each key of `gate.toml`.

## The labels in French

The admin and the inbox show these labels in French when the language of the person is French ([how to get the screens in French](../getting-started/install.md#the-screens-in-french)):

```{french-labels}
Agents
Purpose
Contact group
Make a new key
Key end date
Requesters
Requester groups
Active :: active
Can stop an agent from the inbox
Stop the agent
The agent says
not verified
```
