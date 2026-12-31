# Gate behaviour

This page gives what the {term}`gate` and reststroke do at each step of a {term}`tool call`, in the order of the code. Each check gives its code, and the {term}`audit entry` or the log line that it writes.

The routes, and the shape of each request and answer, are in [Gate interface](gate-interface.md). The decisions and their reasons are in [ADR-004: The gate asks reststroke before each call](../adr/004-gate-interface.md).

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

In key mode, a request with no key gets its refusal with no request to reststroke. Each refusal of step 2 writes one `WARNING` line that names the reason and never the key. The reasons are no key, a refused key, a disabled agent, an ended key, and no answer from reststroke.

The check of step 2 has no cache, so a disable or a new key acts at once. Each HTTP request with a key costs one request to reststroke. For a tool call, see [The requests that a call costs](#the-requests-that-a-call-costs).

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

An answer of reststroke that the gate cannot use gives `no_answer` and a `WARNING` line. So does a missing answer, a late answer or an error of reststroke at the arrival or at the forward of the first call (steps 5 and 6). The error `unknown_requester`, with HTTP 400 or 422, gives "no" with the reason `not_allowed`.

On "pending", the gate seals a handle for the call ([The handle](#the-handle)). It takes the {term}`deadline` only from the key `deadline` of that answer, at the arrival or at the forward of a call that waits again.

A deadline that is absent, not a text, not ISO 8601 or with no UTC offset gives `no_answer` and the `reststroke_reason_code` `bad_deadline`. A deadline that has passed gives `call_expired`.

A call that no handle can hold gives `no_answer` and a `WARNING` line with `code=bad_call`. A handle holds a call id of 1 to 32 bytes with no U+0000, and a deadline on or before 9999-12-31 in UTC. In these three cases, the gate makes no handle.

:::{dropdown} Where in the code
- The order of the HTTP checks: `host_check_options()` in `reststroke.gate.server`, then `http_middleware()` in `reststroke.gate.agent_key`. In sign-in mode, the token check of `sign_in_provider()` in `reststroke.gate.sign_in` runs after the revision.
- The checks of a `tools/call`: `GateMiddleware.on_call_tool()` in `reststroke.gate.server`.
- The handle: `_new_handle()` in `reststroke.gate.server`.
:::

### The requests that a call costs

A host that sets a request limit on reststroke counts the requests of the agent like this. The table counts the requests that the gate sends to reststroke for one request of the agent, the check of the key included in key mode.

| Request of the agent | Key mode | Sign-in mode |
| --- | --- | --- |
| The list of the tools | 1, plus 1 for each tool server | 1 for each tool server |
| A call that is refused at its arrival, or that waits | 2 | 1 |
| A call accepted at once | 4 | 3 |
| The same, when the tool server gives no answer | 3 | 2 |
| A come back while the call waits | 2 | 1 |
| A come back of an accepted call | 4 | 3 |

The requests are the check of the key, the arrival or the come back, the forward and the outcome. A call to a tool server whose list is not stored yet first sends that list: one more. A call that the gate refuses before the arrival (a missing field, for example) sends no arrival. The table does not list each request of an MCP session: each HTTP request with a key still costs one.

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
| 9 | Check that the requester can see each {term}`target record`, then read the versions of [`RESTSTROKE_TARGET_VERSION`](settings.md#reststroke_target_version). | A target code of [The rights and the target records](reason-codes.md#the-rights-and-the-target-records) |
| 10 | Read the rights of the requester, and count the calls above the rights of the day. | `daily_limit_reached` ([`RESTSTROKE_DAILY_ABOVE_RIGHTS_LIMIT`](settings.md#reststroke_daily_above_rights_limit)) |
| 11 | Lock the "accept" rules that have a {term}`daily budget`, in pk order, then evaluate the rules. | A code of [A rule decides or observes a call](reason-codes.md#a-rule-decides-or-observes-a-call) |
| 12 | Class the call within or above the rights of the requester. | None |
| 13 | Store the call and its records. | None |

### The records of the arrival

Step 13 writes these records, in this order:

- the {term}`session` and the call. A call that waits gets its deadline, its arrival time plus [`RESTSTROKE_DEADLINE_SECONDS`](settings.md#reststroke_deadline_seconds), which the {term}`fingerprint` covers;
- the decision of the rule, for a call that a rule accepted or refused;
- the audit entry of the arrival, with no actor and the code of the refusal or of the rule;
- one audit entry for each fact of steps 9 and 10, in their order;
- one audit entry for each {term}`rule on trial` that matched or failed in step 11.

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

A failure is no answer, an error, a late answer, or an answer that the gate cannot use, at the later answer or at the forward. A "pending" answer with no usable deadline gives "pending" with the same handle and its deadline. On "no", the reason is empty for a call that the gate already forwarded.

### The handle

The gate seals the handle with AES-256-GCM-SIV under the {term}`handle secret`, with a random nonce of 12 bytes. A handle is 178 characters of base64url, whatever the call, and two handles of the same values differ. Without the secret, a handle shows none of its values.

A handle with a changed character, or sealed with another secret, does not open. The gate does not start when the installed OpenSSL has no AES-GCM-SIV: `gate not started: the installed OpenSSL has no AES-GCM-SIV`.

A restart of the gate keeps the handles. An instance of the gate opens the handles of another instance that reads the same secret, and a new secret makes each old handle unknown.

A handle works once. The forward gives "yes" to one request only, so a come back after the forward gets "no" with an empty reason. Of two come backs at the same time with one handle, one runs the call.

A cancel of a come back (`notifications/cancelled`) leaves the handle as it was. The next come back gets the answer that reststroke gives then. Once reststroke has recorded the forward, that answer is "no" with an empty reason, also when the cancel came while the tool ran.

In key mode, when reststroke does not answer the check of the agent key, the gate refuses the HTTP request itself with 503 `no_answer`. A "yes" of the forward with no requester gives `no_answer`, and the next come back gets "no" with an empty reason.

The description of the tool `reststroke-answer` tells the agent that a handle:

- lives until the deadline that the "pending" result gives, then gets `call_expired`;
- survives a restart of the gate;
- works once: after the forward, a come back gets "no" with an empty reason, which does not say that the call ran;
- stays after a failure of reststroke, or a cancel before the forward, so the agent asks again with it;
- gives `call_changed`, with no run, for a call changed after a person accepted it.

## The check of the content

On the later answer "yes", the gate checks the content that reststroke gives against the handle, then asks the forward. The checks run in this order. Steps 1 to 4 write no audit entry, and step 5 is the forward, which writes the entries of [The forward](#the-forward).

| Order | Check | When it fails, the agent gets | Log line |
| --- | --- | --- | --- |
| 1 | reststroke gives a usable content: a server, a tool and a requester that are texts and not empty, and arguments that are an object. | "pending" with the same handle | `WARNING` with `code=bad_content` |
| 2 | Its digest is the content digest of the handle. | `call_changed` | `WARNING` with `code=call_changed` |
| 3 | The config of the gate still names the tool server of the call. | `no_answer` | `WARNING` with `code=unknown_server` |
| 4 | The deadline has not passed during these checks. | `call_expired` | None |
| 5 | reststroke answers the forward "yes" ([The forward](#the-forward)). | "no" with its reason; "pending" with the same handle on "pending" or a failure | None |
| 6 | That "yes" names a requester and a stable identifier. | `no_answer` | None |
| 7 | That requester is the requester of the content. | `call_changed` | `WARNING` with `code=call_changed` |
| 8 | The tool server gives a result. | `forward_failed` | `WARNING` with the type of the fault |

Past the deadline, "pending" becomes `call_expired`. A call that fails steps 1 to 4 stays accepted in reststroke.

The content digest covers the server, the tool, the arguments and the requester in the canonical form of the fingerprint ([The fingerprint uses a canonical form](../adr/003-reststroke-storage.md#the-fingerprint-uses-a-canonical-form) in ADR-003). So arguments that PostgreSQL gives back in another form match at step 2.

The tool server gets the arguments in their stored form, the form that the person saw. It equals what the agent sent under the canonical form, not byte for byte.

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
| 6 | For a call within the rights, the requester may still use the tool. | `requester_right_lost` |
| 7 | For a call that persons accepted, each one can still decide it, in the order of their decisions. | `no_right_to_decide`, `own_call_above_rights` or `own_call_reserved` |
| 8 | For a call that a rule accepted, the tool is not a {term}`tool to review`. | `tool_to_review` |
| 9 | When the {term}`number of approvals` of the call is above 1 now, enough distinct persons accepted it. | `several_approvals` |
| 10 | The requester can still see each target record. | A target code of [The rights and the target records](reason-codes.md#the-rights-and-the-target-records) |
| 11 | No target record changed since the arrival ([`RESTSTROKE_TARGET_VERSION`](settings.md#reststroke_target_version)). | `target_changed` |

When all the checks hold, the call becomes forwarded, with one audit entry, then one entry for each fact of the checks. The gate gets "yes", with the requester and the stable identifier.

When a check fails, the call becomes refused, with no decision. Its audit entry holds the code, and for a code of row 7 the person who lost the {term}`right to decide`. The signal `call_refused` goes out.

Each check reads the database at this moment, with no cache. Some rows need more words:

- Row 7: the right of each person must cover the {term}`sensitivity level <sensitivity level of the call>` of the call now, the larger of the stored level and the level of the rules in force. A call that a rule accepted has no person to check.
- Rows 8 and 9: the call is refused and does not wait again. A call that waits again gets a deadline that the fingerprint covers, so a person could refuse it but not accept it.
- Row 9: the number is the largest of the stored number, the number of the tool now, and the number of the rules in force for the stored arguments.
- Row 11: an error of the function of the host, a value that is not a text, or a target record with no stored version counts as a change. The function runs in a savepoint, so no error goes up.

The audit entries of row 7 name their person in `AuditEntry.person`, and so do the entries `superuser_only_decision` of the forward. Their actor stays empty, because reststroke acts at the forward.

### The mismatch: the call waits again

When the fingerprints differ, or the call has no acceptance, the call waits again. It becomes pending, and its audit entry holds the code `fingerprint_mismatch` and the fingerprint that the forward computed.

A call that a rule accepted has no deadline, so it gets one from its arrival time, as at the arrival. A call that a person accepted keeps its deadline, and a deadline already past lets the next pass of `expire_calls` expire the call. The signal `call_waiting` goes out, and the gate gives the agent "pending".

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

On the come back, the gate sends no `fastmcp` key, so a FastMCP tool server runs the highest version of the tool.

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

reststroke stores the report only for a forwarded call with no outcome, before [`RESTSTROKE_OUTCOME_SECONDS`](settings.md#reststroke_outcome_seconds) after its forward. It writes one audit entry, from forwarded to forwarded, with `outcome_succeeded` or `outcome_failed` and the fingerprint of the forward. An error while writing it cancels the outcome.

A report outside these limits gets the error `outcome_not_open` ([Errors](gate-interface.md#errors)) and changes nothing. The {term}`scheduled job` [`expire_calls`](../how-to/scheduled-jobs.md#expire_calls) gives the outcome "unknown" to each forwarded call with no outcome after that delay ([The outcome of a forwarded call](reason-codes.md#the-outcome-of-a-forwarded-call)).

### The answer of the tool server

The result reaches the agent as the tool server sent it, the same on both paths. These parts pass:

- each content block;
- the structured content, also a value that is not an object. Toward an agent of 2025-11-25, it goes under `result` when it or the output schema of the tool is not an object;
- the error flag;
- the `_meta`, without the keys of the link and the `serverInfo` of the tool server. The gate adds its own `serverInfo`.

A tool error with no content reaches the agent with no content.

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

{py:func}`~reststroke.tools.definitions.store_definitions` locks the rows of the named tools, in pk order. It saves a definition, with no `name`, only when its canonical form changed, and the tool then becomes a tool to review.

A served tool that reststroke does not know is left out, because only the {term}`host` adds a tool. A known tool that the report does not name keeps its definition.

A report that reststroke refuses after it reads the server forgets the tools of that server. The codes are `invalid_field` on `tools` and `invalid_character`. A refusal before reststroke reads the server forgets nothing, and the notice then covers it.

{py:func}`~reststroke.tools.definitions.forget_definitions` locks each tool of the server, in pk order, as a stored report does. It empties the definition and the reviewed fingerprint of each one, and writes one `WARNING` line with the server and the code.

The line gives the server with `%r`, so a control character shows as an escape. Both fields are guarded (`Tool._GUARDED_FIELDS`), so an admin page that read the tool before does not write them back. A review that commits before the forget is erased by it.

The forget is sticky: a later stored report does not make a tool reviewed, even when it brings back the reviewed definition. A review of a tool with no definition is refused with `definition_unknown`.

The gate sends the notice also when reststroke already forgot in the same request. The notice runs the same forget, and a second notice forgets and logs again. A server name with U+0000 or a surrogate forgets nothing. A notice that fails writes a `WARNING` line at the gate, and the next list sends the report and the notice again.

### Open and closed tool servers

Each tool server is closed when the gate starts. A call to a closed tool server makes the gate list it first, after it reads the fields of the agent.

If the tool server is still closed, the agent gets `no_answer`, and reststroke gets no arrival. A `WARNING` line says that the tool server is closed. A fault of that list is only logged, and a cancel by the agent goes up.

The FastMCP `Client` of an agent lists the tools after the result of a call, to read the output schemas, not before it. So a call by name can reach the gate with no list before it.

A call to an open tool server sends no tool report. The come back does not read whether the tool server is open.

When reststroke does not learn of a refused report, only the log of the gate names the tool server. Another gate on the same tool server learns of the change at its own next list.

## The changes of an agent and its list

A disable of an agent, a new key, the end of a key and a requester who leaves the list each refuse the {term}`open calls <open call>` of the agent. This section gives when, with which code, and under which locks.

### A disable or a new key

`Agent.save()` refuses each pending or accepted call of the agent in its transaction, when it saves the agent as disabled or with a new key hash. The code is `agent_disabled`, or `agent_key_changed` for an active agent with a new key.

Each refused call gets one audit entry: no actor, the old status to refused, the code and the fingerprint computed then. It gets no decision, and the signal `call_refused` goes out after the commit.

The refusal is for good. After an enable or a new key, the call stays refused, and a later acceptance gets `already_decided`. A forwarded call does not change.

`Agent.save()` locks the agent row and compares the key hash with the stored one. So a save that keeps the key of an active agent, such as a new name, leaves the calls alone.

The save writes the agent row, then reads the open calls under a row lock. So a decision or a forward at the same time waits and finds the call refused.

`QuerySet.update()` skips `Agent.save()`, so a host that disables agents in bulk calls `save()` on each. The page of the agent saves through `save_agent()`, which writes an `AgentStateEntry` with the person in the same transaction. A failed record cancels the stop.

The stop from the {term}`inbox` (`stop_agent()`) writes only the flag, so a key made after the agent was read stays.

### The end of a key

`Agent.key_end_date` is a day or empty, in `TIME_ZONE`; the end day itself still works. A new key keeps it, so that the key does not outlive the date.

No save happens when the day passes. The arrival, the forward and, in {term}`key mode`, the check of each HTTP request refuse the key from the next day.

The first pass of [`expire_calls`](../how-to/scheduled-jobs.md#expire_calls), `refuse_ended_key_calls()`, refuses each open call of an agent whose end day has passed, with `agent_key_ended`. Each refusal gets the audit entry and the signal of a disable.

The refusal comes at the first pass after midnight, not at midnight. A waiting call past its deadline and its end day gets the code of the first pass that reaches it: `agent_key_ended` or `deadline_passed`.

The refusal is for good: a later end day, or none, does not reopen the call. The summary line of the command does not count these refusals.

The forward reads the agent row with no lock. A forward that reads the date just before a person moves it earlier passes, and so does an open call whose past date a person moves later before the pass. A disable or a new key stops the open calls at once.

### A requester who leaves the list

The list of an agent is two many-to-many fields, and a person can also leave a group of the list. `reststroke.agent_lists` listens to these changes, which call no `Agent.save()`:

- `m2m_changed`, with `post_remove` and `post_clear`, on `Agent.requesters`, `Agent.requester_groups` and `User.groups`;
- the delete of a `Group`.

Each change refuses, in its transaction, each open call whose requester the list no longer names, read after the change with `Agent.may_act_for()`. Each refused call gets one audit entry with no actor, the code `requester_left_list`, and no decision.

A requester who stays in the list, as a person or through another group, keeps their calls. The later answer and the forward give `not_allowed`, or `requester_left_list` once the list names the requester again. The refusal is for good.

A change that writes several entries runs in {py:func}`~reststroke.agent_lists.one_change`: the page of the agent, a page of the users that inherits {py:class}`~reststroke.admin.OneListChangeAdmin`, and `seed_demo`. Its search runs once, at the end, with the list after the whole change.

So a requester whom the change moves from one entry to another keeps their calls. Outside this block, each removal refuses at once: code that moves a requester with `set()` or with two writes refuses their calls.

### The locks of a change

A change of the list locks, in pk order, each agent whose list it may shrink, also with no open call. It then reads the open calls in a later statement. It finds the agents from the `Agent` field, or from the `pk_set`, the `pre_clear` or the `pre_delete` of a group.

The locks come in one order: the row of the requester, then the agent row, then the calls. A call above the rights locks the requester row before the agent row. `reststroke.membership_entries` locks the rows of the persons, in pk order, at `pre_add`, `pre_remove` and `pre_clear`.

The arrival reads the agent under a shared lock (`FOR SHARE`), so the arrivals of one agent do not wait for each other. It reads the flag, the key hash, the end date and the list again under that lock, so an arrival and a change at the same time end refused in both orders.

A call for a requester outside the list takes no lock of its own on the row of the person. The forward reads the agent row and the list with no lock, so it keeps this order.

Each read of the list, `Agent.may_act_for()` and `Agent.list_names()`, is one statement. So under READ COMMITTED it sees one state of a list that one save changes.

The two passes of `expire_calls` lock the calls (`FOR UPDATE`, `SKIP LOCKED`). They then take `FOR KEY SHARE SKIP LOCKED` on the rows of the requesters, in pk order, and move only the calls whose row they got. They lock no agent row, and a call that they leave goes to the next pass.

### Changes that skip the refusal

Two cases leave an open call for a requester outside the list:

- an administrator adds a group to the list while another removes a person from that group, and a call arrives in the same few milliseconds;
- a write that skips the signals: a direct write to the `through` rows, a data migration, or raw SQL.

The forward refuses such a call while the list does not name the requester, and that refusal is not for good. Until the forward, the later answer gives "pending" or "yes", and a person can still accept the call.

A change of the account of the requester, such as an inactive account or a lost right, is not a change of the list: the forward checks it ([The forward](#the-forward)).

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
