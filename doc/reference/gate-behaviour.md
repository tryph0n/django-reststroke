# Gate behaviour

This page gives what the {term}`gate` and reststroke do at each step of a {term}`tool call`, in the order of the code. Each check gives its code, and the {term}`audit entry` or the log line that it writes.

The routes, and the shape of each request and answer, are in [Gate interface](gate-interface.md). The decisions and their reasons are in [ADR-004: Interface between a gate and reststroke](../adr/004-gate-interface.md).

## The steps of a call

An {term}`agent` sends a call to the gate, which sends its {term}`arrival` to reststroke. A call that waits for a person needs a {term}`come back` of the agent, and an accepted call needs a {term}`forward`.

Each step has its section:

| Step | Who runs it | When |
| --- | --- | --- |
| [The arrival at the gate](#the-arrival-at-the-gate) | The gate | The agent sends `tools/call`. |
| [The arrival in reststroke](#the-arrival-in-reststroke) | reststroke | The gate sends the arrival. |
| [The come back](#the-come-back) | The gate | The agent calls the tool `reststroke-answer` with the {term}`handle` of its call. |
| [The check of the content](#the-check-of-the-content) | The gate | The later answer of reststroke is "yes". |
| [The forward](#the-forward) | reststroke | The gate asks to forward an accepted call. |
| [What a tool server gets](#what-a-tool-server-gets) | The gate | reststroke answers "yes" to the forward. |
| [The outcome](#the-outcome) | The gate, then reststroke | The {term}`tool server` answers the call. |
| [The tool report](#the-tool-report) | The gate, then reststroke | The gate lists the tools of a tool server. |

[What the gate serves over MCP](#what-the-gate-serves-over-mcp) gives the {term}`MCP` requests that the gate takes, before these steps.

## The arrival at the gate

The gate checks each HTTP request of the agent, then each `tools/call`, up to the result of the tool. Before the arrival, reststroke stores no call and writes no audit entry.

### The checks of each HTTP request

Each HTTP request of the agent first meets these checks, in this order:

1. The Host and Origin headers: a refusal ends the request ([`allowed_hosts`](gate-config.md#allowed_hosts)), and the gate asks reststroke nothing.
2. In {term}`key mode`, the check of the {term}`agent key` by reststroke, which writes no audit entry. A refusal ends the request ([The refusals of the gate in key mode](gate-interface.md#the-refusals-of-the-gate-in-key-mode)).
3. The revision, and the size of an `initialize` that the gate rewrites ([The revisions and the body limit](#the-revisions-and-the-body-limit)).
4. In {term}`sign-in mode`, the check of the {term}`token`: a refused token gets HTTP 401 ([ADR-007](../adr/007-gate-sign-in.md)).
5. The body limit of the MCP library ([The revisions and the body limit](#the-revisions-and-the-body-limit)).
6. The entrance: the closed list of methods ([The methods and the capabilities](#the-methods-and-the-capabilities)).

### The checks of a call

The gate checks a `tools/call` in this order. The fields of `_meta` are in [Set up the agent program](../how-to/gate-and-agent.md#9-set-up-the-agent-program).

| Order | Check | When it fails, the agent gets |
| --- | --- | --- |
| 1 | Sign-in mode only: the token gives an issuer, a subject and the requester claim, each a non-empty text. | `no_answer` |
| 2 | Each required field is a non-empty text, in the order of {py:data}`~reststroke.gate.server.REQUIRED_FIELDS`. In sign-in mode, the token gives the {term}`requester`. | `missing_field`, with the field |
| 3 | An optional field is a text. | Nothing: the gate leaves the field out. |
| 4 | The tool server is open. The gate lists a closed one first ([Open and closed tool servers](#open-and-closed-tool-servers)). | `no_answer`, and reststroke gets no arrival |
| 5 | reststroke answers the arrival "yes". | "no" with its reason, or a handle on "pending" |
| 6 | reststroke answers the forward "yes" ([The forward](#the-forward)). | "no" with its reason, or a handle on "pending" |
| 7 | That "yes" names a requester and a {term}`stable identifier`. | `no_answer` |
| 8 | That requester is the one that the gate sent. | `call_changed`, and a `WARNING` line |
| 9 | The tool server gives a result ([What a tool server gets](#what-a-tool-server-gets)). | `forward_failed`, and a `WARNING` line |

Steps 1 to 3 send nothing to reststroke. Step 4 may send a tool report and its notice, but no arrival: steps 1 to 4 store no call and write no audit entry.

From step 5, reststroke has stored the call and its audit entries. After step 6, reststroke holds the call as forwarded, so a failure of steps 7 to 9 gives it the {term}`outcome "unknown"` later.

An answer of reststroke that the gate cannot use gives `no_answer` and a `WARNING` line. The error `unknown_requester`, with HTTP 400 or 422, gives "no" with the reason `not_allowed`.

On "pending", the gate seals a handle for the call ([The come back](#the-come-back)). A {term}`deadline` that has passed gives `call_expired`. A call that no handle can hold gives `no_answer` and a `WARNING` line with `code=bad_call`.

:::{dropdown} Where in the code
- The order of the HTTP checks: `host_check_options()` in `reststroke.gate.server`, then `http_middleware()` in `reststroke.gate.agent_key`. In sign-in mode, the token check of `sign_in_provider()` in `reststroke.gate.sign_in` runs after the revision.
- The checks of a `tools/call`: `GateMiddleware.on_call_tool()` in `reststroke.gate.server`.
- The handle: `_new_handle()` in `reststroke.gate.server`.
:::

## The arrival in reststroke

{py:func}`~reststroke.calls.arrivals.receive_call` runs these steps in order. Steps 1 to 3 refuse with an error and store nothing ([Errors](gate-interface.md#errors)). Steps 4 to 13 run in one transaction, with one reading of the clock.

Steps 4 to 7 always run, and the code of a later step replaces the code of an earlier one. Steps 8 to 12 run only when no step before refused the call. A call that steps 4 to 10 refuse is stored with its code, and with no decision and no cited rule.

| Order | Step | Code of a refusal |
| --- | --- | --- |
| 1 | Find the agent of the agent key. | `unknown_agent`, an error |
| 2 | Look for U+0000 or a surrogate code point in the names and the references. | `invalid_character`, an error |
| 3 | Find the requester, the tool and its {term}`rules <rule>`. An unknown tool is an error only for a requester in the list of the agent. | `unknown_requester` or `unknown_tool`, an error |
| 4 | Check the arguments against the declaration of the tool. | A code of [The arguments of the call](reason-codes.md#the-arguments-of-the-call) |
| 5 | Lock the row of the requester, for a call {term}`above the rights` of a requester in the list. | None |
| 6 | Check the agent, under a shared lock of its row. | `agent_disabled`, else `agent_key_changed`, else `agent_key_ended` |
| 7 | Read again whether the list of the agent names the requester. | `requester_not_allowed` |
| 8 | Check that the requester is active. | `inactive_requester` |
| 9 | Check that the requester can see each {term}`target`, then read the versions of [`RESTSTROKE_TARGET_VERSION`](settings.md#reststroke_target_version). | A target code of [The rights and the targets](reason-codes.md#the-rights-and-the-targets) |
| 10 | Read the rights of the requester, and count the calls above the rights of the day. | `daily_limit_reached` ([`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](settings.md#reststroke_daily_above_rights_limit)) |
| 11 | Lock the "accept" rules that have a {term}`daily budget`, in pk order, then evaluate the rules. | A code of [A rule decides or observes a call](reason-codes.md#a-rule-decides-or-observes-a-call) |
| 12 | Class the call within or above the rights of the requester. | None |
| 13 | Store the call and its records. | None |

### The records of the arrival

Step 13 writes these records, in this order:

- the {term}`session` and the call. A call that waits gets its deadline, its arrival time plus [`RESTSTROKE_DEADLINE_SECONDS`](settings.md#reststroke_deadline_seconds), which the {term}`fingerprint` covers;
- the decision of the rule, for a call that a rule accepted or refused;
- the audit entry of the arrival, with the code of the refusal or of the rule;
- one audit entry for each fact of steps 9 and 10, in their order;
- one audit entry for each {term}`rule in observation` that matched or failed in step 11.

A call that waits sends the signal `call_waiting`, and a refused call sends `call_refused` ([Signals](public-api.md#signals)).

## The come back

The agent comes back with the tool `reststroke-answer` and the handle of its call. The gate runs these checks in order. Steps 1 to 5 write no audit entry: the later answer of reststroke only reads ([The later answer](gate-interface.md#the-later-answer)).

| Order | Check | When it fails, the agent gets |
| --- | --- | --- |
| 1 | Sign-in mode only: the token gives the person, as at the arrival. | `no_answer` |
| 2 | The `agent_key` field of `_meta` is a non-empty text. | `missing_field`, with the field |
| 3 | The handle opens with the {term}`handle secret`, the key holds no U+0000 or surrogate, and the agent owns the handle. | `unknown_handle` |
| 4 | The deadline of the handle has not passed. | `call_expired` |
| 5 | reststroke gives the later answer "yes". | "no" with its reason, or "pending" with the same handle |
| 6 | The content of the call is the one that the handle covers ([The check of the content](#the-check-of-the-content)). | See that section |

The handle holds the {term}`call id`, the owner digest, the content digest and the deadline, rounded down to the second. The owner is the hash of the agent key, plus the issuer and the subject of the token in sign-in mode.

The owner check comes before the deadline check, so the holder of the handle of another agent learns nothing, not even that it is past. The gate compares the two owner digests in constant time.

A failure of reststroke at step 5 leaves the call as it was: the agent gets "pending", and the handle works again. Once the deadline has passed, the agent gets `call_expired` instead of "pending".

## The check of the content

On the later answer "yes", the gate checks the content that reststroke gives against the handle, then asks the forward. The checks run in this order. Steps 1 to 4 write no audit entry, and step 5 is the forward, which writes the entries of [The forward](#the-forward).

| Order | Check | When it fails, the agent gets | Log line |
| --- | --- | --- | --- |
| 1 | reststroke gives a usable content: server, tool, arguments and requester. | "pending" with the same handle | `WARNING` with `code=bad_content` |
| 2 | Its digest is the content digest of the handle. | `call_changed` | `WARNING` with `code=call_changed` |
| 3 | The config of the gate still names the tool server of the call. | `no_answer` | `WARNING` with `code=unknown_server` |
| 4 | The deadline has not passed during these checks. | `call_expired` | None |
| 5 | reststroke answers the forward "yes" ([The forward](#the-forward)). | "no" with its reason; "pending" with the same handle on "pending" or a failure | None |
| 6 | That "yes" names a requester and a stable identifier. | `no_answer` | None |
| 7 | That requester is the requester of the content. | `call_changed` | `WARNING` with `code=call_changed` |
| 8 | The tool server gives a result. | `forward_failed` | `WARNING` with the type of the fault |

Past the deadline, "pending" becomes `call_expired`. A call that fails steps 1 to 4 stays accepted in reststroke.

After step 5, reststroke holds the call as forwarded, so a failure of steps 6 to 8 gives it the outcome "unknown" later. The forward gives "yes" to one request only, so the call reaches its tool {term}`at most once`.

At step 8, a 2026-07-28 link first lists the tools on the connection of the call. This list goes to no one and reports nothing to reststroke ([`mcp_revision`](gate-config.md#mcp_revision)).

:::{dropdown} Where in the code
The tool `reststroke-answer` is built in {py:func}`~reststroke.gate.server.build_gate`. The come back is its function `reststroke_answer()`, and the check of the content is `_run_checked()`. The list before the call is `_list_before_call()`.
:::

## The forward

{py:func}`~reststroke.calls.forwards.forward_call` locks the row of the call, then computes its fingerprint again. It compares it with the fingerprint of the last acceptance of the call.

A call whose {term}`status <status of a call>` is not accepted does not change and gets no audit entry. The gate gets the answer of its status ([The answer](gate-interface.md#the-answer)).

When the two fingerprints are equal, reststroke checks the rights again, in this order. The first check that fails gives its {term}`reason code`:

| Order | Check | Reason code |
| --- | --- | --- |
| 1 | The list of the agent still names the requester. | `requester_left_list` |
| 2 | The agent key has not ended, by the day in `TIME_ZONE`. | `agent_key_ended` |
| 3 | The tool still exists. | `tool_removed` |
| 4 | The arguments still match the declaration of the tool. | `declaration_changed` |
| 5 | The requester is active. | `inactive_requester` |
| 6 | For a call within the rights, the requester can still make calls to the tool. | `requester_right_lost` |
| 7 | For a call that persons accepted, each one can still decide it, in the order of their decisions. | `no_right_to_decide`, `own_call_above_rights` or `own_call_reserved` |
| 8 | For a call that a rule accepted, the tool is not a {term}`tool to review`. | `tool_to_review` |
| 9 | When the {term}`number of approvals` of the call is above 1 now, enough distinct persons accepted it. | `several_approvals` |
| 10 | The requester can still see each target. | A target code of [The rights and the targets](reason-codes.md#the-rights-and-the-targets) |
| 11 | No target changed since the arrival ([`RESTSTROKE_TARGET_VERSION`](settings.md#reststroke_target_version)). | `target_changed` |

When all the checks hold, the call becomes forwarded, with one audit entry, then one entry for each fact of the checks. The gate gets "yes", with the requester and the stable identifier.

When a check fails, the call becomes refused, with no decision. Its audit entry holds the code, and for a code of row 7 the person who lost the {term}`right to decide`. The signal `call_refused` goes out.

### The mismatch: the call waits again

When the fingerprints differ, or the call has no acceptance, the call waits again. It becomes pending, and its audit entry holds the code `fingerprint_mismatch` and the fingerprint that the forward computed.

A call that a rule accepted has no deadline, so it gets one from its arrival time, as at the arrival. The signal `call_waiting` goes out, and the gate gives the agent "pending".

The stored fingerprint stays the one of the arrival. So a person can refuse the call, but an acceptance is refused with `fingerprint_mismatch` ([A person decides a call](reason-codes.md#a-person-decides-a-call)).

## What a tool server gets

The gate sends a forwarded call to its tool server at the arrival, through the proxy of FastMCP, or at the come back. The `_meta` of the call holds only these keys:

| Key | Value |
| --- | --- |
| `io.github.tryph0n.reststroke/requester` | The requester that reststroke recorded. |
| `io.github.tryph0n.reststroke/stable_id` | The stable identifier of the call. |
| `progressToken` | The own token of the link, when it sets one. |
| `io.modelcontextprotocol/protocolVersion`, `clientInfo`, `clientCapabilities` and `logLevel` | On a 2026-07-28 link only: the keys of the link. `clientCapabilities` is `{}`, and `logLevel` is `debug`. |
| `fastmcp` | At the arrival only: the highest version of the tool in the last list of the proxy. |

No value of the agent passes: no other key of its `_meta`, no trace context and no HTTP header. The link declares no sampling, elicitation or roots, so a tool server cannot ask the agent.

The link follows no redirect, and it sends the call once, with no input response. The progress of the tool reaches the agent on both paths, and its log messages and change notices stop at the gate.

The revision of the link is the [`mcp_revision`](gate-config.md#mcp_revision) of the tool server, which gives the rules of each revision.

## The outcome

When the tool server answers, the gate reports the {term}`outcome` to reststroke before the result goes to the agent. It reports once, and it never sends a report again.

| What the tool server gives | The gate reports | The agent gets |
| --- | --- | --- |
| A result with no error flag | `succeeded` | The result |
| A result with `isError` true | `failed` | The result, as a tool error |
| No result: a fault, the end of [`tool_time_limit`](gate-config.md#tool_time_limit), a redirect, or a failed list before the call | Nothing | `forward_failed` |
| A result that is not final: on a 2026-07-28 link, a `resultType` other than `complete`, or none; `input_required` on either link | Nothing | `forward_failed` |

The gate does not check a result against the output schema of the tool. A report that fails writes a `WARNING` line at the gate, and the agent still gets the result.

reststroke stores the report only for a forwarded call with no outcome, before [`RESTSTROKE_OUTCOME_SECONDS`](settings.md#reststroke_outcome_seconds) after its forward. It writes one audit entry, from forwarded to forwarded, with `outcome_succeeded` or `outcome_failed` and the fingerprint of the forward.

A report outside these limits gets the error `outcome_not_open` ([Errors](gate-interface.md#errors)) and changes nothing. The {term}`scheduled job` [`expire_calls`](../how-to/scheduled-jobs.md#expire_calls) gives the outcome "unknown" to each forwarded call with no outcome after that delay ([The outcome of a forwarded call](reason-codes.md#the-outcome-of-a-forwarded-call)).

### The answer of the tool server

The result reaches the agent as the tool server sent it, the same on both paths. These parts pass:

- each content block;
- the structured content, also a value that is not an object. Toward an agent of 2025-11-25, it goes under `result` when it or the output schema of the tool is not an object;
- the error flag;
- the `_meta`, without the keys of the link and the `serverInfo` of the tool server. The gate adds its own `serverInfo`.

## The tool report

On each `tools/list` of a tool server, the gate sends a {term}`tool report` to reststroke, then gives the tools to the agent. One list and its report run at a time for each tool server.

The tool server is closed from the start of the list, and it opens only when reststroke stores the report. A list that the tool server fails writes a `WARNING` line, which names the server, its revision and the other revision to try. Then no report goes out.

The answer of reststroke to the report decides what the gate does next:

| Answer of reststroke | What the gate does | The tool server |
| --- | --- | --- |
| HTTP 200 | It gives the tools to the agent. | Open |
| HTTP 400, 413, 415 or 422 | It sends the notice of the refusal, with the code of the answer, or `status_<NNN>` when the answer holds no short code. | Closed |
| Another status, a fault, or the end of a [time limit](gate-config.md#the-time-limits) | It sends no notice. | Closed |

When the report is not stored, the list that the agent gets leaves out the tools of that tool server. A definition reaches the report as the tool server served it, with each `$ref`.

### What reststroke stores and forgets

{py:func}`~reststroke.tools.definitions.store_definitions` locks the rows of the named tools, in pk order. It saves a definition only when its canonical form changed, and the tool then becomes a tool to review.

A served tool that reststroke does not know is left out, because only the {term}`host` adds a tool. A known tool that the report does not name keeps its definition.

A report that reststroke refuses after it reads the server forgets the tools of that server. The codes are `invalid_field` on `tools` and `invalid_character`. A refusal before reststroke reads the server forgets nothing, and the notice then covers it.

{py:func}`~reststroke.tools.definitions.forget_definitions` locks each tool of the server, in pk order. It empties the definition and the reviewed fingerprint of each one, and writes one `WARNING` line with the server and the code.

The forget is sticky: a later stored report does not make a tool reviewed, even when it brings back the reviewed definition. A review of a tool with no definition is refused with `definition_unknown`.

The notice runs the same forget, and a second notice forgets and logs again. A server name with U+0000 or a surrogate forgets nothing. A notice that fails writes a `WARNING` line at the gate, and the next list sends the report and the notice again.

### Open and closed tool servers

Each tool server is closed when the gate starts. A call to a closed tool server makes the gate list it first, after it reads the fields of the agent.

If the tool server is still closed, the agent gets `no_answer`, and reststroke gets no arrival. A `WARNING` line says that the tool server is closed.

A call to an open tool server sends no tool report. The come back does not read whether the tool server is open.

## What the gate serves over MCP

This section gives what the gate takes from an agent over MCP, and what it announces. A request outside these limits reaches no tool server.

### The revisions and the body limit

The gate accepts two MCP revisions ({py:data}`~reststroke.gate.revisions.ACCEPTED_REVISIONS`):

| Revision | How the agent uses it |
| --- | --- |
| `2025-11-25` | It opens an MCP session with `initialize`. |
| `2026-07-28` | It names the revision in each request, with no MCP session. |

A header `MCP-Protocol-Version` outside this list gets the error -32022 with HTTP 400. Its `id` is `null`, and its data gives `supported` as `["2026-07-28"]`. An `initialize` that offers another revision gets `2025-11-25`.

The body limit is 4 MiB ({py:data}`~reststroke.gate.revisions.BODY_LIMIT`), the limit of the MCP library, which answers a larger body with HTTP 413. An `initialize` that the rewrite of its revision makes larger than the limit gets 413 from the gate.

### The methods and the capabilities

The list of methods is closed ({py:data}`~reststroke.gate.server.PASSED_REQUESTS`). A method that a later MCP version adds is refused too.

| Method | What the gate does |
| --- | --- |
| `initialize`, `server/discover` and `ping` | It answers itself. |
| `tools/list` | It lists the tools of each tool server, with a report ([The tool report](#the-tool-report)). |
| `tools/call` | It runs the steps of this page. The tool `reststroke-answer` is the come back. |
| Any other request | Error -32601 (Method not found), with the message "The gate does not pass this request." |

A notification passes the list, but no notification of the agent reaches a tool server. The gate drops the key `fastmcp` from the `_meta` of each request, so the agent cannot choose the version of a tool.

The gate announces only the tools: its `capabilities` is `{"tools": {}}`, at `initialize` and at `server/discover`. It announces no prompts, resources, logging, change notices or MCP Apps extension.

`server/discover` also gives `supportedVersions` as `["2026-07-28"]`. The version of `serverInfo` is the version of reststroke.

No log message of a tool server reaches the agent, and the gate takes no `logging/setLevel`. No `inputResponses` and no request state of the agent reach a tool server.

### The settings of FastMCP

{py:func}`~reststroke.gate.server.build_gate` sets these options of FastMCP:

| Option | Value | Effect |
| --- | --- | --- |
| `fastmcp.settings.telemetry_mode` | `"off"` | The link to a tool server takes no trace context from a call of the agent. |
| `dereference_schemas` | `False`, on the gate and on the proxy of each tool server | A definition reaches the agent and the tool report as served, with each `$ref`. |
| `provider_error_strategy` | `"raise"`, on the proxy of each tool server | A failed list of a tool server raises, so no report goes out and the tool server stays closed. |
